"""v1 work order slice 1 (D-127): loopback port hygiene, embed URL alias, dashboard hardening."""
from __future__ import annotations

import inspect
import json
import os
import re
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def _unit_ports() -> dict[str, int]:
    """Loopback ports the deployed units bind, read from the repo's own unit files."""
    ports: dict[str, int] = {}
    embed = (REPO / "deploy/jetson/noema-embed-server.service").read_text(encoding="utf-8")
    ports["embed"] = int(re.search(r"--port (\d+)", embed).group(1))
    llama = (REPO / "deploy/jetson/noema-llama-server.service").read_text(encoding="utf-8")
    ports["llama"] = int(re.search(r"NOEMA_LLAMA_PORT=(\d+)", llama).group(1))
    dash = (REPO / "deploy/systemd/noema-dashboard.service").read_text(encoding="utf-8")
    ports["dashboard"] = int(re.search(r"NOEMA_DASHBOARD_PORT=(\d+)", dash).group(1))
    return ports


class LoopbackPortTests(unittest.TestCase):
    def test_trt_edge_llm_default_does_not_collide_with_deployed_services(self):
        from noema_orin.inference_backend import TensorRTEdgeLLMBackend

        default = inspect.signature(TensorRTEdgeLLMBackend.__init__).parameters["base_url"].default
        port = urllib.parse.urlsplit(default).port
        taken = _unit_ports()
        self.assertNotIn(port, taken.values(), f"TRT Edge-LLM default {default} collides with {taken}")

    def test_trt_edge_llm_guide_uses_the_backend_default_port(self):
        from noema_orin.inference_backend import TensorRTEdgeLLMBackend

        default = inspect.signature(TensorRTEdgeLLMBackend.__init__).parameters["base_url"].default
        port = urllib.parse.urlsplit(default).port
        guide = (REPO / "docs/NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md").read_text(encoding="utf-8")
        self.assertNotIn(f"127.0.0.1:{_unit_ports()['embed']}", guide)
        self.assertIn(f"127.0.0.1:{port}", guide)


class EmbedUrlAliasTests(unittest.TestCase):
    def _clean(self) -> dict[str, str]:
        return {k: v for k, v in os.environ.items() if k not in ("NOEMA_EMBED_URL", "NOEMA_TRT_EMBED_URL")}

    def test_new_name_is_honoured_alone(self):
        from noema_orin.embedder import HttpTrtEmbedder, default_embedder

        env = {**self._clean(), "NOEMA_EMBED_URL": "http://127.0.0.1:8082/v1"}
        with patch.dict(os.environ, env, clear=True):
            emb = default_embedder()
        self.assertIsInstance(emb, HttpTrtEmbedder)
        self.assertEqual(emb.base_url, "http://127.0.0.1:8082/v1")

    def test_new_name_wins_over_legacy(self):
        from noema_orin.embedder import default_embedder

        env = {**self._clean(), "NOEMA_EMBED_URL": "http://127.0.0.1:8082/v1",
               "NOEMA_TRT_EMBED_URL": "http://127.0.0.1:9999/v1"}
        with patch.dict(os.environ, env, clear=True):
            emb = default_embedder()
        self.assertEqual(emb.base_url, "http://127.0.0.1:8082/v1")

    def test_legacy_name_still_works_and_absence_means_null(self):
        from noema_orin.embedder import HttpTrtEmbedder, NullEmbedder, default_embedder

        with patch.dict(os.environ, {**self._clean(), "NOEMA_TRT_EMBED_URL": "http://127.0.0.1:8082/v1"}, clear=True):
            self.assertIsInstance(default_embedder(), HttpTrtEmbedder)
        with patch.dict(os.environ, self._clean(), clear=True):
            self.assertIsInstance(default_embedder(), NullEmbedder)

    def test_dashboard_reports_semantic_memory_for_either_name(self):
        from noema_orin.dashboard.state import DashboardStateReader

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)
            (cfg / "m01.env").write_text("NOEMA_EMBED_URL=http://127.0.0.1:8082/v1\n", encoding="utf-8")
            (cfg / "m02.env").write_text("NOEMA_TRT_EMBED_URL=http://127.0.0.1:8082/v1\n", encoding="utf-8")
            (cfg / "m03.env").write_text("NOEMA_INFERENCE_MODE=local_first\n", encoding="utf-8")
            fake = types.SimpleNamespace(config_dir=cfg)
            mode = DashboardStateReader._agent_mode
            self.assertTrue(mode(fake, "m01", {})["semantic_memory"])
            self.assertTrue(mode(fake, "m02", {})["semantic_memory"])
            self.assertFalse(mode(fake, "m03", {})["semantic_memory"])


class _Reader:
    def snapshot(self):
        return {"agents": []}

    def __getattr__(self, name):
        def _empty(*_a, **_k):
            return {}
        return _empty


class DashboardHardeningTests(unittest.TestCase):
    def _serve(self, **kw):
        from noema_orin.dashboard.server import create_dashboard_server

        srv = create_dashboard_server(host="127.0.0.1", port=0, reader=_Reader(), controller=object(), **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_every_response_carries_security_headers(self):
        base = self._serve()
        for path in ("/", "/static/app.js", "/api/health", "/missing-static-file"):
            try:
                resp = urllib.request.urlopen(base + path, timeout=3)
            except urllib.error.HTTPError as err:
                resp = err
            with resp:
                headers = resp.headers
                self.assertEqual(headers.get("X-Frame-Options"), "DENY", path)
                self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff", path)
                self.assertEqual(headers.get("Referrer-Policy"), "no-referrer", path)
                csp = headers.get("Content-Security-Policy") or ""
                self.assertIn("frame-ancestors 'none'", csp, path)
                self.assertIn("default-src 'self'", csp, path)
                self.assertIn("script-src 'self'", csp, path)
                self.assertNotIn("unsafe-eval", csp, path)

    def test_query_string_token_is_not_accepted(self):
        base = self._serve(read_token="read-tok-1")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(base + "/api/snapshot?token=read-tok-1", timeout=3)
        self.assertEqual(ctx.exception.code, 401)

    def test_bearer_and_cookie_tokens_still_work(self):
        base = self._serve(read_token="read-tok-1")
        for headers in ({"Authorization": "Bearer read-tok-1"}, {"Cookie": "noema_dash_token=read-tok-1"}):
            req = urllib.request.Request(base + "/api/snapshot", headers=headers)
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                json.loads(resp.read().decode("utf-8"))

    def test_cookie_token_is_url_decoded_like_the_ui_encodes_it(self):
        token = "a+b/c=d%e"
        base = self._serve(read_token=token)
        cookie = "noema_dash_token=" + urllib.parse.quote(token, safe="")
        req = urllib.request.Request(base + "/api/snapshot", headers={"Cookie": cookie})
        with urllib.request.urlopen(req, timeout=3) as resp:
            self.assertEqual(resp.status, 200)

    def test_ui_never_puts_the_token_in_a_url_and_uses_a_strict_cookie(self):
        app_js = (REPO / "src/noema_orin/dashboard/static/app.js").read_text(encoding="utf-8")
        self.assertNotIn('params.set("token"', app_js)
        self.assertRegex(app_js, r"noema_dash_token=.*SameSite=Strict")


if __name__ == "__main__":
    unittest.main()
