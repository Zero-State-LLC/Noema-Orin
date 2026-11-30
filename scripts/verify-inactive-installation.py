#!/usr/bin/env python3
"""Credential-free acceptance for an operator-prepared isolated installation.

Run with candidate/.venv/bin/python -I from outside the checkout. This never
installs anything. All reported diagnostics are fixed, bounded labels.
"""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import zipfile

ORIN_SHA256 = 'cb14c852ffc33d80a14111ce2b9d77f0330c15d7678b77ded3c91fabf1855a41'
CLIENT_SHA256 = '9cb416d074d110c553777d912ccbe9a6b80cafe23d7150c2fa5efafca873232e'
WHEELS = (('noema-orin', 'noema_orin', '0.0.1', 'noema_orin-0.0.1-py3-none-any.whl', ORIN_SHA256),
          ('noema-client', 'noema_client', '0.3.0', 'noema_client-0.3.0-py3-none-any.whl', CLIENT_SHA256))


class Refused(Exception):
    """An acceptance invariant did not hold."""


def require(condition):
    if not condition:
        raise Refused()


def safe_path(path):
    """Reject symlink components, including a symlinked candidate parent."""
    require(path.is_absolute() and path == path.resolve())
    require(not any(p.is_symlink() for p in (path, *path.parents)))
    return path


def validate_paths(candidate_root, active_prefix):
    root = safe_path(Path(candidate_root))
    prefix = safe_path(Path(active_prefix))
    require(root.is_dir() and prefix.is_dir() and prefix == root / '.venv')
    return root, prefix


def check_wheel(wheel, package, package_name):
    """Compare all package members, including data, excluding generated metadata."""
    safe_path(wheel)
    safe_path(package)
    expected = set()
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)))
        for member in archive.infolist():
            parts = PurePosixPath(member.filename).parts
            require(parts and not PurePosixPath(member.filename).is_absolute()
                    and '..' not in parts and '\\' not in member.filename)
            if parts[0] != package_name or member.is_dir():
                continue
            require((member.external_attr >> 16) & 0o170000 != 0o120000)
            installed = safe_path(package.parent.joinpath(*parts))
            require(installed.is_file() and installed.read_bytes() == archive.read(member))
            expected.add(installed.relative_to(package).as_posix())
    actual = set()
    for path in package.rglob('*'):
        safe_path(path)
        if path.is_file() and '__pycache__' not in path.relative_to(package).parts:
            actual.add(path.relative_to(package).as_posix())
    require(expected and actual == expected)


def check_metadata(dist, prefix, wheel):
    """Validate the actual installed metadata resource before reading its version."""
    require(isinstance(dist, importlib.metadata.PathDistribution))
    # PathDistribution's resource path is needed here, not locate_file(''),
    # which returns site-packages even when the dist-info itself is a symlink.
    directory = safe_path(Path(dist._path))
    require(directory.is_dir() and directory.is_relative_to(prefix)
            and directory.name.endswith('.dist-info'))
    metadata = safe_path(directory / 'METADATA')
    require(metadata.is_file())
    with zipfile.ZipFile(wheel) as archive:
        require(metadata.read_bytes() == archive.read(directory.name + '/METADATA'))


def check_startup_hooks(site):
    """Refuse site entries Python's site module can execute at startup.

    Every acceptance child would run them before any guarded code. This catches
    drift; it cannot defend against a hook built to subvert this interpreter.
    """
    safe_path(site)
    require(not any(entry.name.endswith('.pth')
                    or entry.name.split('.', 1)[0] in ('sitecustomize', 'usercustomize')
                    for entry in site.iterdir()))


GUARD = '''import sys, socket, resource, signal

# The sink is capped by the kernel while the child runs, not after it exits.
# Keep write failures catchable and make the hard limit non-increasable.
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (16384, 16384))

def _deny(*args, **kwargs):
    raise RuntimeError('NETWORK_REFUSED')

def _audit(event, args):
    if event.startswith('socket.') and event not in ('socket.__new__',):
        _deny()
    if event in ('subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.fork', 'os.exec'):
        _deny()

sys.addaudithook(_audit)
socket.socket.connect = _deny
socket.socket.connect_ex = _deny
socket.create_connection = _deny
socket.getaddrinfo = _deny
'''


def run_child(python, sandbox, code):
    """Execute only installed code with no inherited credentials or user config."""
    home = sandbox / 'home'
    home.mkdir(exist_ok=True)
    env = {'HOME': str(home), 'XDG_CONFIG_HOME': str(home / 'config'),
           'XDG_CACHE_HOME': str(home / 'cache'), 'TMPDIR': str(sandbox),
           'PATH': str(python.parent), 'LANG': 'C.UTF-8'}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, \
            tempfile.TemporaryDirectory(prefix='fresh-cache-', dir=sandbox) as cache:
        # -B stops cache writes, not reads. Select an empty lookup namespace
        # before interpreter startup so unchecked-hash installed caches cannot run.
        result = subprocess.run([str(python), '-I', '-B', '-X', 'pycache_prefix=' + cache,
                                 '-c', GUARD + '\n' + code],
                                cwd=sandbox, env=env, stdout=out, stderr=err,
                                timeout=20, check=False)
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(16385), err.read(16385)
        require(len(stdout) <= 16384 and len(stderr) <= 16384)
        return subprocess.CompletedProcess(result.args, result.returncode,
                                           stdout.decode('utf-8'), stderr.decode('utf-8'))


def snapshot(sandbox):
    return sorted((str(p.relative_to(sandbox)),
                   hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
                  for p in sandbox.rglob('*'))


def cli_checks(python, sandbox):
    fixture = sandbox / 'fixture.json'
    fixture.write_text('{"observation":{"synthetic":true}}', encoding='utf-8')
    for args, code, status in [
        (['--profile', 'hosted', '--dry-run', '--fixture', str(fixture)], 0, 'ATTEMPTED'),
        ([], 1, 'REFUSED'),
        (['--profile', 'hosted', '--fixture', str(fixture)], 1, 'REFUSED'),
    ]:
        result = run_child(python, sandbox,
            f"import runpy; sys.argv = ['noema_orin'] + {args!r}; runpy.run_module('noema_orin', run_name='__main__')")
        require(result.returncode == code and not result.stderr)
        require(json.loads(result.stdout)['status'] == status)
    missing = sandbox / 'missing-players'
    code = f'''
import runpy, pathlib
_missing = pathlib.Path({str(missing)!r})
def _phase2_audit(event, args):
    if event == 'import' and args[0].split('.')[0] == 'noema_client':
        raise RuntimeError('CLIENT_IMPORT_REFUSED')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        path = pathlib.Path(args[0]) if isinstance(args[0], str) else None
        if path is not None and (path == _missing or _missing in path.parents):
            raise RuntimeError('STORE_ACCESS_REFUSED')
sys.addaudithook(_phase2_audit)
sys.argv = ['noema_orin.players', '--agency-phase2', '--member', 'm03', '--root', str(_missing)]
try:
    runpy.run_module('noema_orin.players', run_name='__main__')
finally:
    if any(name == 'noema_client' or name.startswith('noema_client.') for name in sys.modules):
        raise RuntimeError('CLIENT_IMPORT_REFUSED')
'''
    before = snapshot(sandbox)
    result = run_child(python, sandbox, code)
    require(result.returncode == 4 and not result.stderr and not missing.exists())
    require(json.loads(result.stdout) == {'status': 'AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED',
                                         'claim_label': 'NOT_COMPUTABLE'})
    require(before == snapshot(sandbox))


def verify(candidate_root, orin_sha256, client_sha256):
    root, prefix = validate_paths(candidate_root, sys.prefix)
    require(sys.flags.isolated == 1)
    require(orin_sha256 == ORIN_SHA256 and client_sha256 == CLIENT_SHA256)
    safe_path(root / 'wheels')
    python = prefix / 'bin/python'
    # A venv interpreter commonly symlinks to the base interpreter. sys.prefix,
    # not that legitimate executable link, is the installation boundary.
    require(python.is_file())
    for distribution, package, version, filename, digest in WHEELS:
        wheel = safe_path(root / 'wheels' / filename)
        require(hashlib.sha256(wheel.read_bytes()).hexdigest() == digest)
        dist = importlib.metadata.distribution(distribution)
        check_metadata(dist, prefix, wheel)
        require(dist.version == version)
        require(safe_path(Path(dist.locate_file(''))).is_relative_to(prefix))
        spec = importlib.util.find_spec(package)
        require(spec is not None and spec.origin is not None)
        origin = safe_path(Path(spec.origin))
        require(origin.is_relative_to(prefix))
        check_startup_hooks(origin.parent.parent)
        check_wheel(wheel, origin.parent, package)
    with tempfile.TemporaryDirectory(prefix='inactive-acceptance-') as temporary:
        sandbox = Path(temporary).resolve()
        result = run_child(python, sandbox, f'''
import importlib, pathlib
for name in ('noema_orin', 'noema_client'):
    module = importlib.import_module(name)
    assert pathlib.Path(module.__file__).resolve().is_relative_to(pathlib.Path({str(prefix)!r}))
''')
        require(result.returncode == 0 and not result.stdout and not result.stderr)
        cli_checks(python, sandbox)


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused()


def main(argv=None):
    try:
        parser = SafeParser(add_help=False)
        parser.add_argument('--candidate-root', required=True)
        parser.add_argument('--orin-sha256', required=True)
        parser.add_argument('--client-sha256', required=True)
        args = parser.parse_args(argv)
        verify(args.candidate_root, args.orin_sha256, args.client_sha256)
    except Exception:
        print('REFUSED INACTIVE_INSTALLATION')
        return 1
    print('PASS INACTIVE_INSTALLATION')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
