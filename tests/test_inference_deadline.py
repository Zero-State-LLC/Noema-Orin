"""Local subprocess deadline tests. No external service or credentials."""
import os
import signal
import socket
import threading
import time
import unittest
import urllib.request
from unittest.mock import patch

from noema_orin.inference_deadline import DeadlineError, run_bounded, run_llama_call, run_request


class DeadlineTests(unittest.TestCase):
    def test_result_and_bound_method_without_pickle(self):
        class Adapter:
            def __init__(self):
                self.lock = threading.Lock()
            def chat(self):
                return {"text": "ok"}
        self.assertEqual(run_bounded(Adapter().chat, timeout=1), {"text": "ok"})

    def test_timeout_reaps_child_before_return(self):
        def hang():
            time.sleep(20)
        # Assert only this helper's child. Other suite-owned subprocesses may
        # legitimately remain alive, and waitpid(-1) can reap an unrelated one.
        spawned = []
        real_fork = os.fork
        def capture_fork():
            pid = real_fork()
            if pid > 0:
                spawned.append(pid)
            return pid
        before = time.monotonic()
        with patch('noema_orin.inference_deadline.os.fork', side_effect=capture_fork):
            with self.assertRaisesRegex(DeadlineError, '^inference_deadline_exceeded$'):
                run_bounded(hang, timeout=.2)
        self.assertLess(time.monotonic() - before, .7)
        self.assertEqual(len(spawned), 1)
        with self.assertRaises(ChildProcessError):
            os.waitpid(spawned[0], os.WNOHANG)

    def test_aggregate_fallback_deadline(self):
        def chain():
            for _ in range(6):
                time.sleep(.07)
            return {"unexpected": True}
        with self.assertRaises(DeadlineError):
            run_bounded(chain, timeout=.2)

    def test_stop_and_fixed_errors(self):
        class Stop:
            def __init__(self):
                self.at = time.monotonic() + .1
            def is_set(self):
                return time.monotonic() >= self.at
        with self.assertRaisesRegex(DeadlineError, '^inference_stopped$'):
            run_bounded(lambda: time.sleep(20), timeout=1, stop=Stop())
        def fail():
            raise ValueError('private prompt token')
        with self.assertRaisesRegex(DeadlineError, '^inference_worker_failed$') as caught:
            run_bounded(fail, timeout=1)
        self.assertNotIn('private', repr(caught.exception))

    def test_invalid_deadlines_rejected_before_worker_launch(self):
        methods = ((run_bounded, lambda: None), (run_request, {}), (run_llama_call, {}))
        with patch('noema_orin.inference_deadline._exec_worker') as execute, \
                patch('noema_orin.inference_deadline.socket.socketpair') as channel:
            for method, argument in methods:
                for timeout in (0, -1, float('nan'), float('inf'), True, '5', None, 10**400, -(10**400)):
                    with self.subTest(method=method.__name__, timeout=timeout):
                        with self.assertRaisesRegex(DeadlineError, '^inference_deadline_invalid$') as err:
                            method(argument, timeout=timeout)
                        self.assertIsNone(err.exception.__context__)
            execute.assert_not_called()
            channel.assert_not_called()

    def test_oversized_result(self):
        with self.assertRaisesRegex(DeadlineError, '^inference_worker_failed$'):
            run_bounded(lambda: {'text': 'x' * 1100000}, timeout=1)

    def test_no_parent_descriptor_growth(self):
        directory = '/proc/self/fd' if os.path.isdir('/proc/self/fd') else '/dev/fd'
        before = len(os.listdir(directory))
        for _ in range(12):
            self.assertEqual(run_bounded(lambda: {'ok': True}, timeout=1), {'ok': True})
        self.assertEqual(len(os.listdir(directory)), before)

    def test_inherited_descriptors_closed_and_state_not_mutated(self):
        reader, writer = os.pipe()
        state = []
        def invoke():
            state.append('child')
            try:
                os.fstat(writer)
            except OSError:
                return {'closed': True}
            return {'closed': False}
        try:
            self.assertEqual(run_bounded(invoke, timeout=1), {'closed': True})
            self.assertEqual(state, [])
            os.write(writer, b'x')
            self.assertEqual(os.read(reader, 1), b'x')
        finally:
            os.close(reader)
            os.close(writer)

    def test_thread_context_denied(self):
        errors = []
        def invoke():
            try:
                run_bounded(lambda: {}, timeout=1)
            except DeadlineError as exc:
                errors.append(str(exc))
        worker = threading.Thread(target=invoke)
        worker.start()
        worker.join()
        self.assertEqual(errors, ['inference_deadline_unsupported'])

    def test_real_loopback_slow_headers_and_body(self):
        for body in (False, True):
            with self.subTest(body=body):
                listener = socket.socket()
                listener.bind(('127.0.0.1', 0))
                listener.listen(1)
                port = listener.getsockname()[1]
                server = os.fork()
                if server == 0:
                    try:
                        connection, _ = listener.accept()
                        connection.recv(4096)
                        if body:
                            connection.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n')
                        while True:
                            connection.sendall(b'x' if body else b'X')
                            time.sleep(.04)
                    except BaseException:
                        pass
                    os._exit(0)
                listener.close()
                try:
                    def request():
                        with urllib.request.urlopen('http://127.0.0.1:%d/' % port, timeout=2) as response:
                            return response.read().decode()
                    started = time.monotonic()
                    with self.assertRaises(DeadlineError):
                        run_bounded(request, timeout=.2)
                    self.assertLess(time.monotonic() - started, .7)
                finally:
                    os.kill(server, signal.SIGKILL)
                    os.waitpid(server, 0)


if __name__ == '__main__':
    unittest.main()
