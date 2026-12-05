"""Actual adapter exec qualification against subprocess-owned loopback peers."""
import contextlib
import gc
import json
import select
import subprocess
import sys
import os
import socket
import threading
import time
import unittest
from unittest.mock import patch

from noema_orin.inference_deadline import DeadlineError, run_request


def _serve(mode):
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(4)
    if mode == 'aggregate':
        fixed_content = b'{"choices":[]}'
    elif mode == 'oversized':
        fixed_content = json.dumps({'choices': [{'message': {'content': json.dumps({'value': 'x' * 1100000})}}]}).encode()
    else:
        fixed_content = json.dumps({'choices': [{'message': {'content': '{"action":"WAIT"}'}}]}).encode()
    print(listener.getsockname()[1], flush=True)
    while True:
        peer, _ = listener.accept()
        try:
            raw = b''
            while b'\r\n\r\n' not in raw:
                chunk = peer.recv(4096)
                if not chunk:
                    raise ConnectionError
                raw += chunk
            # Drain the whole request body before replying and closing. Closing
            # with unread bytes makes the kernel send RST, which can discard the
            # response before the real client reads it (observed on Linux CI).
            head, _, body = raw.partition(b'\r\n\r\n')
            length = 0
            for line in head.split(b'\r\n')[1:]:
                name, _, value = line.partition(b':')
                if name.strip().lower() == b'content-length':
                    length = int(value.strip())
            while len(body) < length:
                chunk = peer.recv(65536)
                if not chunk:
                    raise ConnectionError
                body += chunk
            if mode == 'headers':
                while True:
                    peer.sendall(b'X')
                    time.sleep(.03)
            elif mode == 'body':
                peer.sendall(b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 100000\r\n\r\n')
                while True:
                    peer.sendall(b'x')
                    time.sleep(.03)
            else:
                if mode == 'aggregate':
                    time.sleep(.35)
                header = (
                    b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: '
                    + str(len(fixed_content)).encode()
                    + b'\r\n\r\n'
                )
                peer.sendall(header + fixed_content)
                # Half-close write direction and wait for the client to finish
                # reading and close so Linux loopback never truncates large
                # (>1 MiB) responses with a teardown RST before urllib reads EOF.
                peer.shutdown(socket.SHUT_WR)
                peer.settimeout(2.0)
                while peer.recv(4096):
                    pass
        except (OSError, ConnectionError):
            pass
        finally:
            peer.close()


@contextlib.contextmanager
def server(mode):
    process = subprocess.Popen([sys.executable, __file__, '--server', mode],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               close_fds=True)
    try:
        deadline = time.monotonic() + 5.0
        line = bytearray()
        fd = process.stdout.fileno()
        while not line.endswith(b'\n'):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                raise AssertionError('fixture server startup failed')
            chunk = os.read(fd, 64)
            if not chunk:
                raise AssertionError('fixture server exited before reporting port')
            line.extend(chunk)
        yield int(line.strip())
    finally:
        process.stdout.close()
        process.kill()
        process.wait(timeout=5)


def request(port):
    return {'base_url': 'http://127.0.0.1:%d/v1' % port, 'model': 'fixture',
            'timeout': 10, 'system': 'fixture-system', 'user': 'fixture-user',
            'num_predict': 80, 'tier': None, 'response_format': {'type': 'json_object'},
            'breaker': {'consecutive_failures': 0, 'open_until_ts': 0}, 'cloud': 2}


class ExecTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'NOEMA_INFERENCE_MODE': 'local_first',
            'MEMORY_SYNC_URL': '', 'MEMORY_SYNC_TOKEN': '', 'NOEMA_LOCAL_LLM_BASE': '',
            'NOEMA_DECIDE_LOCAL_FALLBACK': '1'})
        self.env.start()
        # An absent local override must use the explicitly serialized base URL.
        os.environ.pop('NOEMA_LOCAL_LLM_BASE', None)
        self.addCleanup(self.env.stop)

    def test_actual_adapter_success_from_threaded_parent(self):
        with server('success') as port:
            output = []
            errors = []
            def invoke():
                try:
                    output.append(run_request(request(port), timeout=3))
                except BaseException as exc:
                    errors.append(str(exc))
            worker = threading.Thread(target=invoke)
            worker.start()
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(output, [{'answer': {'action': 'WAIT'}, 'flags': [True, False, False],
                                      'cloud': 2, 'failures': 0, 'open_until': 0}])

    def test_slow_headers_and_body_child_reaped(self):
        for mode in ('headers', 'body'):
            with self.subTest(mode=mode), server(mode) as port:
                from noema_orin import inference_deadline
                original = inference_deadline.subprocess.Popen
                children = []
                def launch(*args, **kwargs):
                    child = original(*args, **kwargs)
                    children.append(child)
                    return child
                start = time.monotonic()
                with patch.object(inference_deadline.subprocess, 'Popen', side_effect=launch):
                    with self.assertRaisesRegex(DeadlineError, '^inference_deadline_exceeded$'):
                        run_request(request(port), timeout=.4)
                self.assertLess(time.monotonic() - start, .9)
                self.assertEqual(len(children), 1)
                self.assertIsNotNone(children[0].returncode)
                with self.assertRaises(ChildProcessError):
                    os.waitpid(children[0].pid, os.WNOHANG)

    def test_actual_sequential_local_and_fallback_share_deadline(self):
        with server('aggregate') as port:
            started = time.monotonic()
            with self.assertRaisesRegex(DeadlineError, '^inference_deadline_exceeded$'):
                run_request(request(port), timeout=.65)
            self.assertLess(time.monotonic() - started, 1.1)

    def test_oversized_response_is_sanitized(self):
        with server('oversized') as port:
            with self.assertRaisesRegex(DeadlineError, '^inference_worker_failed$') as caught:
                run_request(request(port), timeout=3)
            self.assertNotIn('xxxx', repr(caught.exception))

    def test_repeated_exec_does_not_leak_descriptors(self):
        directory = '/proc/self/fd' if os.path.isdir('/proc/self/fd') else '/dev/fd'
        with server('success') as port:
            # Earlier tests can leave unreachable I/O objects for cyclic collection.
            # Measure only descriptors live when this test starts its requests.
            gc.collect()
            count = len(os.listdir(directory))
            for _ in range(5):
                self.assertEqual(run_request(request(port), timeout=3)['answer'], {'action': 'WAIT'})
            self.assertEqual(len(os.listdir(directory)), count)

    def test_stalled_request_upload_is_bounded_and_reaped(self):
        from noema_orin import inference_deadline
        original = subprocess.Popen
        children = []
        def launch(*args, **kwargs):
            child = original([sys.executable, '-c', 'import time; time.sleep(30)'], **kwargs)
            children.append(child)
            return child
        config = request(1)
        config['user'] = 'x' * 900000
        started = time.monotonic()
        with patch.object(inference_deadline.subprocess, 'Popen', side_effect=launch):
            with self.assertRaisesRegex(DeadlineError, '^inference_deadline_exceeded$'):
                run_request(config, timeout=.25)
        self.assertLess(time.monotonic() - started, .8)
        self.assertIsNotNone(children[0].returncode)
        with self.assertRaises(ChildProcessError):
            os.waitpid(children[0].pid, os.WNOHANG)

    def test_parent_exception_still_reaps_worker(self):
        from noema_orin import inference_deadline
        original = subprocess.Popen
        children = []
        def launch(*args, **kwargs):
            child = original(*args, **kwargs)
            children.append(child)
            return child
        with patch.object(inference_deadline.subprocess, 'Popen', side_effect=launch):
            with patch.object(inference_deadline.select, 'select', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    run_request(request(1), timeout=3)
        self.assertIsNotNone(children[0].returncode)
        with self.assertRaises(ChildProcessError):
            os.waitpid(children[0].pid, os.WNOHANG)

    def test_worker_excludes_world_credentials_and_parent_fds(self):
        from noema_orin import inference_deadline
        original = subprocess.Popen
        calls = []
        def launch(*args, **kwargs):
            calls.append((args, kwargs))
            return original(*args, **kwargs)
        with patch.dict(os.environ, {'NOEMA_TOKEN': 'fixture-not-a-real-token',
                                    'NOEMA_SCOPE': 'fixture-private-scope'}):
            with patch.object(inference_deadline.subprocess, 'Popen', side_effect=launch):
                run_request(request(1), timeout=3)
        self.assertEqual(len(calls), 1)
        args, kwargs = calls[0]
        self.assertTrue(kwargs['close_fds'])
        self.assertNotIn('preexec_fn', kwargs)
        self.assertNotIn('NOEMA_TOKEN', kwargs['env'])
        self.assertNotIn('NOEMA_SCOPE', kwargs['env'])
        self.assertNotIn('fixture-system', repr(args))
        self.assertNotIn('fixture-user', repr(args))

    def test_stop_from_other_thread(self):
        with server('body') as port:
            stop = threading.Event()
            timer = threading.Timer(.2, stop.set)
            timer.start()
            try:
                with self.assertRaisesRegex(DeadlineError, '^inference_stopped$'):
                    run_request(request(port), timeout=3, stop=stop)
            finally:
                timer.join()

    def test_invalid_and_oversized_input_does_not_launch(self):
        from noema_orin import inference_deadline
        bad = request(1)
        bad['user'] = 'private-fixture' * 100000
        with patch.object(inference_deadline.subprocess, 'Popen') as launch:
            with self.assertRaisesRegex(DeadlineError, '^inference_request_invalid$') as caught:
                run_request(bad, timeout=1)
            launch.assert_not_called()
        self.assertNotIn('private-fixture', repr(caught.exception))

    def test_preserves_failure_flags_and_breaker(self):
        config = request(1)
        config['breaker'] = {'consecutive_failures': 2, 'open_until_ts': time.time() + 1000}
        result = run_request(config, timeout=3)
        self.assertEqual(result['answer'], {})
        self.assertEqual(result['flags'], [False, False, False])
        self.assertEqual(result['failures'], 2)
        self.assertEqual(result['open_until'], config['breaker']['open_until_ts'])


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--server':
        _serve(sys.argv[2])
    else:
        unittest.main()
