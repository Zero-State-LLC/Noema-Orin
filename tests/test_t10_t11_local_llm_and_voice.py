"""T10 (#164) local CUDA llama-server + JSON schema grammar + S1/S2 routing."""
from __future__ import annotations

import http.server
import json
import threading
import unittest
from unittest.mock import patch

from noema_orin.health import RoleHealthTracker
from noema_orin.llm_client import (
    build_choice_schema,
    call_llama_server,
)


class _FakeLlamaHandler(http.server.BaseHTTPRequestHandler):
    seen_payloads: list[dict] = []
    next_response: dict = {"choice": 1, "why": "repair relay"}

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        self.__class__.seen_payloads.append(body)
        resp = {
            "choices": [
                {"message": {"content": json.dumps(self.__class__.next_response)}}
            ]
        }
        raw = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format, *args):
        return


class LlamaServerAndRoutingTests(unittest.TestCase):
    def test_choice_schema_constrains_enums(self):
        import noema_orin.llm_client as llm_client

        cs = build_choice_schema(4)
        self.assertEqual(cs["type"], "json_schema")
        props = cs["json_schema"]["schema"]["properties"]
        self.assertEqual(props["choice"]["enum"], [0, 1, 2, 3])
        self.assertFalse(hasattr(llm_client, "build_voice_schema"))

    def test_call_llama_server_sends_response_format_and_parses_json(self):
        _FakeLlamaHandler.seen_payloads = []
        _FakeLlamaHandler.next_response = {"choice": 2, "why": "repair damaged relay"}
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeLlamaHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
            out = call_llama_server(
                base_url=url,
                model="qwen2.5-3b-instruct-q4_k_m",
                system="Pick option",
                user="{}",
                response_format=build_choice_schema(3),
                max_tokens=48,
                timeout=5.0,
            )
            self.assertEqual(out, {"choice": 2, "why": "repair damaged relay"})
            self.assertEqual(len(_FakeLlamaHandler.seen_payloads), 1)
            sent = _FakeLlamaHandler.seen_payloads[0]
            self.assertEqual(sent["response_format"]["type"], "json_schema")
            self.assertEqual(sent["response_format"]["json_schema"]["schema"]["properties"]["choice"]["enum"], [0, 1, 2])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_health_tracker_distinguishes_intentional_local_s1_from_fallbacks(self):
        tracker = RoleHealthTracker(role="Rivet-Custodian")
        tracker.record_turn(verb="REPAIR", used_workers_ai=False, used_local_s1=True, source_sequence=10)
        tracker.record_turn(verb="REPAIR", used_workers_ai=False, used_local_s1=True, source_sequence=11)
        tracker.record_turn(verb="HARVEST", used_workers_ai=True, source_sequence=12)
        summary = tracker.summary()
        self.assertEqual(summary["local_s1_calls"], 2)
        self.assertEqual(summary["workers_ai_calls"], 1)
        self.assertEqual(summary["ollama_fallbacks"], 0)
        self.assertEqual(summary["fallback_ratio"], 0.0)


if __name__ == "__main__":
    unittest.main()
