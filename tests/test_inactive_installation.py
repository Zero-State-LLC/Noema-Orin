"""Credential-free verifier unit tests, no installation or host access."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/verify-inactive-installation.py'
spec = importlib.util.spec_from_file_location('inactive_verifier', SCRIPT)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class InstallationTests(unittest.TestCase):
    def test_paths_require_absolute_exact_prefix_and_no_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            prefix = root / '.venv'
            prefix.mkdir()
            self.assertEqual(v.validate_paths(str(root), str(prefix)), (root, prefix))
            for candidate, active in [('relative', str(prefix)), (str(root), str(root))]:
                with self.assertRaises(v.Refused):
                    v.validate_paths(candidate, active)
            (root / 'alias').symlink_to(prefix, target_is_directory=True)
            with self.assertRaises(v.Refused):
                v.validate_paths(str(root), str(root / 'alias'))

    def test_wheel_checks_every_package_member_not_only_python(self):
        with tempfile.TemporaryDirectory() as d:
            # safe_path refuses any symlink up to /, and macOS temp dirs sit under the /var -> /private/var link.
            root = Path(d).resolve()
            package = root / 'noema_orin'
            package.mkdir()
            (package / '__init__.py').write_bytes(b'original')
            (package / 'data.json').write_bytes(b'{}')
            wheel = root / 'test.whl'
            with zipfile.ZipFile(wheel, 'w') as z:
                z.writestr('noema_orin/__init__.py', b'original')
                z.writestr('noema_orin/data.json', b'{}')
                z.writestr('noema_orin-0.0.1.dist-info/RECORD', b'generated')
            v.check_wheel(wheel, package, 'noema_orin')
            (package / 'data.json').write_bytes(b'changed')
            with self.assertRaises(v.Refused):
                v.check_wheel(wheel, package, 'noema_orin')

    def test_wheel_rejects_escaping_and_symlink_members(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            package = root / 'noema_orin'
            package.mkdir()
            outside = root / 'outside'
            outside.write_bytes(b'x')
            (package / '__init__.py').symlink_to(outside)
            wheel = root / 'test.whl'
            with zipfile.ZipFile(wheel, 'w') as z:
                z.writestr('noema_orin/__init__.py', b'x')
            with self.assertRaises(v.Refused):
                v.check_wheel(wheel, package, 'noema_orin')

    def test_child_is_isolated_and_network_refused(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            result = v.run_child(Path(sys.executable), root,
                "import os,socket; assert not any(k.startswith('NOEMA') for k in os.environ); socket.create_connection(('127.0.0.1', 1))")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('NETWORK_REFUSED', result.stderr)

    def test_cli_contract_with_fake_installed_package_and_failures(self):
        import sys
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            package = root / 'fake-site' / 'noema_orin'
            package.mkdir(parents=True)
            (package / '__init__.py').write_text('')
            (package / '__main__.py').write_text(
                "import sys,json\n"
                "ok = '--dry-run' in sys.argv\n"
                "print(json.dumps({'status':'ATTEMPTED' if ok else 'REFUSED'}))\n"
                "raise SystemExit(0 if ok else 1)\n")
            players = package / 'players.py'
            refusal = (
                "import json\n"
                "print(json.dumps({'status':'AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED',"
                "'claim_label':'NOT_COMPUTABLE'}))\nraise SystemExit(4)\n")
            players.write_text(refusal)
            sandbox = root / 'sandbox'
            sandbox.mkdir()
            original = v.run_child
            def fake_installed(python, sandbox, code):
                return original(python, sandbox,
                    f'import sys; sys.path.insert(0,{str(package.parent)!r})\n' + code)
            with patch.object(v, 'run_child', side_effect=fake_installed):
                v.cli_checks(Path(sys.executable), sandbox)
                for unsafe in [
                    "import noema_client\n",
                    "import pathlib; pathlib.Path('missing-players/roles.tsv').read_text()\n",
                    "import pathlib; pathlib.Path('home/state').write_text('changed')\n",
                ]:
                    players.write_text(unsafe + refusal)
                    with self.assertRaises(v.Refused):
                        v.cli_checks(Path(sys.executable), sandbox)
                    state = sandbox / 'home/state'
                    if state.exists():
                        state.unlink()

    def test_public_diagnostics_never_echo_arguments(self):
        import contextlib
        import io
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(v.main(['--unknown-private-marker']), 1)
        self.assertEqual(output.getvalue(), 'REFUSED INACTIVE_INSTALLATION\n')

    def test_timeout_is_set_and_not_inherited_environment(self):
        import sys
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            with patch.object(v.subprocess, 'run', side_effect=v.subprocess.TimeoutExpired('child', 20)) as run:
                with self.assertRaises(v.subprocess.TimeoutExpired):
                    v.run_child(Path(sys.executable), Path(d), 'pass')
                self.assertEqual(run.call_args.kwargs['timeout'], 20)
                self.assertNotIn('PYTHONPATH', run.call_args.kwargs['env'])

    def test_output_files_are_capped_during_child_execution(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            code = '''
import os
try:
    for _ in range(32):
        os.write(1, b'x' * 4096)
except OSError:
    bounded = True
else:
    bounded = False
size = os.fstat(1).st_size
os.ftruncate(1, 0)
os.write(2, ('BOUNDED' if bounded and size <= 16384 else 'UNBOUNDED').encode())
'''
            result = v.run_child(Path(sys.executable), Path(d), code)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(result.stderr, 'BOUNDED')

    def test_unchecked_bytecode_cannot_override_verified_source(self):
        import py_compile
        import sys
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            module = root / 'installed_canary.py'
            module.write_text("VALUE = 'stale'\n")
            py_compile.compile(str(module), doraise=True,
                               invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            module.write_text("VALUE = 'verified'\n")
            result = v.run_child(Path(sys.executable), root,
                f"sys.path.insert(0, {str(root)!r}); import installed_canary; print(installed_canary.VALUE)")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, 'verified\n')

    def test_extra_installed_package_member_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            package = root / 'noema_orin'
            package.mkdir()
            (package / '__init__.py').write_bytes(b'original')
            (package / 'unexpected.json').write_bytes(b'not in the wheel')
            wheel = root / 'test.whl'
            with zipfile.ZipFile(wheel, 'w') as archive:
                archive.writestr('noema_orin/__init__.py', b'original')
            with self.assertRaises(v.Refused):
                v.check_wheel(wheel, package, 'noema_orin')

    def test_sourceless_bytecode_member_refuses(self):
        import py_compile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            package = root / 'noema_orin'
            package.mkdir()
            (package / '__init__.py').write_bytes(b'original')
            shadow = package / 'players'
            shadow.mkdir()
            source = root / 'shadow.py'
            source.write_text("VALUE = 'shadow'\n")
            py_compile.compile(str(source), cfile=str(shadow / '__init__.pyc'), doraise=True)
            wheel = root / 'test.whl'
            with zipfile.ZipFile(wheel, 'w') as archive:
                archive.writestr('noema_orin/__init__.py', b'original')
            with self.assertRaises(v.Refused):
                v.check_wheel(wheel, package, 'noema_orin')

    def test_actual_metadata_directory_and_file_cannot_escape_prefix(self):
        import hashlib
        import importlib.metadata
        import subprocess
        from types import SimpleNamespace
        from unittest.mock import patch
        for linked_directory in (True, False):
            with self.subTest(linked_directory=linked_directory), tempfile.TemporaryDirectory() as d:
                root = Path(d).resolve()
                prefix = root / '.venv'
                site = prefix / 'lib/site-packages'
                package = site / 'noema_orin'
                package.mkdir(parents=True)
                origin = package / '__init__.py'
                origin.write_bytes(b'original')
                (prefix / 'bin').mkdir()
                (prefix / 'bin/python').write_bytes(b'not executed')
                outside = root / 'outside.dist-info'
                outside.mkdir()
                metadata_bytes = b'Name: noema-orin\nVersion: 0.0.1\n'
                (outside / 'METADATA').write_bytes(metadata_bytes)
                metadata = site / 'noema_orin-0.0.1.dist-info'
                if linked_directory:
                    metadata.symlink_to(outside, target_is_directory=True)
                else:
                    metadata.mkdir()
                    (metadata / 'METADATA').symlink_to(outside / 'METADATA')
                (root / 'wheels').mkdir()
                wheel = root / 'wheels/test.whl'
                with zipfile.ZipFile(wheel, 'w') as archive:
                    archive.writestr('noema_orin/__init__.py', b'original')
                    archive.writestr('noema_orin-0.0.1.dist-info/METADATA', metadata_bytes)
                record = ('noema-orin', 'noema_orin', '0.0.1', wheel.name,
                          hashlib.sha256(wheel.read_bytes()).hexdigest())
                dist = importlib.metadata.PathDistribution(metadata)
                with patch.object(v, 'sys', SimpleNamespace(prefix=str(prefix), flags=SimpleNamespace(isolated=1))), \
                        patch.object(v, 'WHEELS', (record,)), \
                        patch.object(v.importlib.metadata, 'distribution', return_value=dist), \
                        patch.object(v.importlib.util, 'find_spec', return_value=SimpleNamespace(origin=str(origin))), \
                        patch.object(v, 'run_child', return_value=subprocess.CompletedProcess([], 0, '', '')), \
                        patch.object(v, 'cli_checks'):
                    with self.assertRaises(v.Refused):
                        v.verify(str(root), v.ORIN_SHA256, v.CLIENT_SHA256)

    def test_site_startup_hooks_refuse_before_acceptance_children(self):
        import hashlib
        import importlib.metadata
        import subprocess
        from types import SimpleNamespace
        from unittest.mock import patch
        # None is the positive control: the same candidate passes without a hook.
        for hook in (None, 'startup.pth', 'sitecustomize.py', 'usercustomize'):
            with self.subTest(hook=hook), tempfile.TemporaryDirectory() as d:
                root = Path(d).resolve()
                prefix = root / '.venv'
                site = prefix / 'lib/site-packages'
                package = site / 'noema_orin'
                package.mkdir(parents=True)
                origin = package / '__init__.py'
                origin.write_bytes(b'original')
                (prefix / 'bin').mkdir()
                (prefix / 'bin/python').write_bytes(b'not executed')
                metadata_bytes = b'Name: noema-orin\nVersion: 0.0.1\n'
                metadata = site / 'noema_orin-0.0.1.dist-info'
                metadata.mkdir()
                (metadata / 'METADATA').write_bytes(metadata_bytes)
                if hook == 'usercustomize':
                    (site / hook).mkdir()
                elif hook is not None:
                    (site / hook).write_text('')
                (root / 'wheels').mkdir()
                wheel = root / 'wheels/test.whl'
                with zipfile.ZipFile(wheel, 'w') as archive:
                    archive.writestr('noema_orin/__init__.py', b'original')
                    archive.writestr('noema_orin-0.0.1.dist-info/METADATA', metadata_bytes)
                record = ('noema-orin', 'noema_orin', '0.0.1', wheel.name,
                          hashlib.sha256(wheel.read_bytes()).hexdigest())
                dist = importlib.metadata.PathDistribution(metadata)
                children = []

                def child(*args):
                    children.append(args)
                    return subprocess.CompletedProcess([], 0, '', '')

                with patch.object(v, 'sys', SimpleNamespace(prefix=str(prefix), flags=SimpleNamespace(isolated=1))), \
                        patch.object(v, 'WHEELS', (record,)), \
                        patch.object(v.importlib.metadata, 'distribution', return_value=dist), \
                        patch.object(v.importlib.util, 'find_spec', return_value=SimpleNamespace(origin=str(origin))), \
                        patch.object(v, 'run_child', side_effect=child), \
                        patch.object(v, 'cli_checks'):
                    if hook is None:
                        v.verify(str(root), v.ORIN_SHA256, v.CLIENT_SHA256)
                        self.assertEqual(len(children), 1)
                    else:
                        with self.assertRaises(v.Refused):
                            v.verify(str(root), v.ORIN_SHA256, v.CLIENT_SHA256)
                        self.assertEqual(children, [])

    def test_subprocess_fake_installed_module(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            package = root / 'noema_orin'
            package.mkdir()
            (package / '__init__.py').write_text('')
            (package / '__main__.py').write_text("import json; print(json.dumps({'status':'ATTEMPTED'}))")
            result = v.run_child(Path(sys.executable), root,
                f"import sys,runpy; sys.path.insert(0,{str(root)!r}); runpy.run_module('noema_orin',run_name='__main__')")
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), '{"status": "ATTEMPTED"}')


if __name__ == '__main__':
    unittest.main()
