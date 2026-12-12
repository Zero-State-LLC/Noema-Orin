"""D-164: a network fault in a turn ends the session; it never ends the process.

On 2026-12-11, during the #355 soak, a Wi-Fi band move cut two HTTP command responses off
mid-body. `http.client.IncompleteRead` is an `HTTPException`, not an `OSError`, so the session
loop's transport-drop guard re-raised it, and m06 and maint-patrol each exited with status 1 and
were restarted by systemd.
"""

import http.client
import unittest

from noema_orin.players import _is_transport_drop


class TransportDropTests(unittest.TestCase):
    def test_a_response_cut_off_mid_body_is_a_transport_drop(self):
        self.assertTrue(_is_transport_drop(http.client.IncompleteRead(b"", 128)))

    def test_every_http_protocol_fault_is_a_transport_drop(self):
        for exc in (
            http.client.BadStatusLine(""),
            http.client.LineTooLong("header line"),
            http.client.ImproperConnectionState(),
            http.client.RemoteDisconnected(),
        ):
            with self.subTest(type(exc).__name__):
                self.assertTrue(_is_transport_drop(exc))

    def test_socket_faults_stay_transport_drops(self):
        for exc in (ConnectionResetError(), ConnectionError(), TimeoutError(), OSError(), EOFError()):
            with self.subTest(type(exc).__name__):
                self.assertTrue(_is_transport_drop(exc))

    def test_a_bug_in_our_code_still_raises(self):
        for exc in (ValueError("x"), KeyError("x"), TypeError("x"), RuntimeError("x"), AttributeError("x")):
            with self.subTest(type(exc).__name__):
                self.assertFalse(_is_transport_drop(exc))


if __name__ == "__main__":
    unittest.main()
