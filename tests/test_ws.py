import importlib.util
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


def _make_connection_closed_error() -> Exception:
    try:
        from websockets.exceptions import ConnectionClosedError

        return ConnectionClosedError(None, None)
    except ModuleNotFoundError:
        class ConnectionClosedError(Exception):
            __module__ = "websockets.exceptions"

        return ConnectionClosedError("gone")


class WsRemovalTests(unittest.TestCase):
    def test_ws_shim_module_deleted(self):
        self.assertIsNone(importlib.util.find_spec("noema_orin.ws"))
        with self.assertRaises(ImportError):
            from noema_orin import ws  # noqa: F401


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class NativeWebSocketGatewayTests(unittest.TestCase):
    def test_native_keepalive_and_connection_closed_retry(self):
        from noema_client.auth import StaticTokenProvider
        from noema_client.errors import FailureClass
        from noema_client.protocol import WebSocketGateway, is_retryable_ws_error

        self.assertTrue(is_retryable_ws_error(_make_connection_closed_error()))

        connect_kwargs: list[dict] = []

        class _FakeSocket:
            def __init__(self, fail_act: bool) -> None:
                self.fail_act = fail_act
                self.closed = False
                self.step = 0

            def send(self, data: str) -> None:
                if self.fail_act and '"type": "ACT"' in data:
                    raise _make_connection_closed_error()

            def recv(self) -> str:
                import json

                self.step += 1
                if self.step == 1:
                    return json.dumps({"type": "HELLO_ACK", "body": {"resume_offered": False}})
                if self.step == 2:
                    return json.dumps({"type": "AUTH_ACK", "body": {"session_id": "s1"}})
                return json.dumps({"type": "ACT_RESULT", "body": {"ok": True, "settled": True}})

            def close(self) -> None:
                self.closed = True

        def _factory(url: str, **kwargs):
            connect_kwargs.append({"url": url, **kwargs})
            return _FakeSocket(fail_act=len(connect_kwargs) == 1)

        gw = WebSocketGateway("ws://127.0.0.1:9/protocol/v1/ws", StaticTokenProvider("t"), connect_factory=_factory)
        result = gw.send_command("WAIT", {}, retries=1)
        self.assertTrue(result.ok)
        self.assertEqual(len(connect_kwargs), 2)
        self.assertEqual(connect_kwargs[0]["ping_interval"], 20)
        self.assertEqual(connect_kwargs[0]["ping_timeout"], 20)

        # When retries are exhausted on ConnectionClosedError, WebSocketGateway classifies RETRYABLE_TRANSPORT.
        def _always_drop(url: str, **kwargs):
            return _FakeSocket(fail_act=True)

        gw2 = WebSocketGateway("ws://127.0.0.1:9/protocol/v1/ws", StaticTokenProvider("t"), connect_factory=_always_drop)
        dropped = gw2.send_command("WAIT", {}, retries=0)
        self.assertFalse(dropped.ok)
        self.assertEqual(dropped.failure, FailureClass.RETRYABLE_TRANSPORT)


if __name__ == "__main__":
    unittest.main()
