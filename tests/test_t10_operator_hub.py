"""T-10 (#403): operator panel links and the read-only hosted health strip (SPEC-DASHBOARD v1 amendment)."""
from __future__ import annotations

import json
import re
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "src/noema_orin/dashboard/static"


class OriginTests(unittest.TestCase):
    def test_accepts_https_origins_and_strips_a_trailing_slash(self):
        from noema_orin.dashboard.operator_hub import normalize_origin

        self.assertEqual(normalize_origin("https://noema.guru"), "https://noema.guru")
        self.assertEqual(normalize_origin("https://noema.guru/"), "https://noema.guru")
        self.assertEqual(normalize_origin(" https://Staging.Example.com:8443 "), "https://staging.example.com:8443")

    def test_plain_http_only_for_loopback(self):
        from noema_orin.dashboard.operator_hub import normalize_origin

        self.assertEqual(normalize_origin("http://127.0.0.1:8787"), "http://127.0.0.1:8787")
        self.assertEqual(normalize_origin("http://localhost:8787"), "http://localhost:8787")
        with self.assertRaises(ValueError):
            normalize_origin("http://noema.guru")

    def test_rejects_anything_that_is_not_a_bare_origin(self):
        from noema_orin.dashboard.operator_hub import normalize_origin

        for bad in ("", None, "noema.guru", "javascript:alert(1)", "ftp://noema.guru",
                    "https://user:pw@noema.guru", "https://noema.guru/admin", "https://noema.guru?x=1",
                    "https://noema.guru#frag", "https://", "https://noema.guru:notaport"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_origin(bad)


class LinkTests(unittest.TestCase):
    def test_hosted_profile_links_out_to_the_admin_pages(self):
        from noema_orin.dashboard.operator_hub import operator_links

        out = operator_links("hosted", "https://noema.guru", studies=False)
        self.assertIsNone(out["reason"])
        self.assertEqual(out["origin"], "https://noema.guru")
        self.assertEqual(
            [(link["id"], link["href"]) for link in out["links"]],
            [("admin", "https://noema.guru/admin"),
             ("agent_watch", "https://noema.guru/admin#agent-watch"),
             ("connect", "https://noema.guru/connect"),
             ("watch", "https://noema.guru/watch")],
        )
        for link in out["links"]:
            self.assertTrue(link["label"])

    def test_studies_link_only_when_enabled(self):
        from noema_orin.dashboard.operator_hub import operator_links

        hrefs = [link["href"] for link in operator_links("hosted", "https://noema.guru", studies=True)["links"]]
        self.assertIn("https://noema.guru/admin/studies", hrefs)
        hrefs = [link["href"] for link in operator_links("hosted", "https://noema.guru", studies=False)["links"]]
        self.assertNotIn("https://noema.guru/admin/studies", hrefs)

    def test_links_follow_the_configured_origin(self):
        from noema_orin.dashboard.operator_hub import operator_links

        out = operator_links("hosted", "https://staging.example.com/", studies=False)
        self.assertTrue(all(link["href"].startswith("https://staging.example.com/") for link in out["links"]))

    def test_offline_profile_shows_no_links(self):
        from noema_orin.dashboard.operator_hub import operator_links

        out = operator_links("offline-spark", "https://noema.guru", studies=True)
        self.assertEqual(out["links"], [])
        self.assertEqual(out["reason"], "OFFLINE_PROFILE")

    def test_unknown_profile_and_bad_origin_fail_closed(self):
        from noema_orin.dashboard.operator_hub import operator_links

        self.assertEqual(operator_links("prod", "https://noema.guru", studies=False)["reason"], "INVALID_PROFILE")
        self.assertEqual(operator_links("prod", "https://noema.guru", studies=False)["links"], [])
        bad = operator_links("hosted", "javascript:alert(1)", studies=False)
        self.assertEqual((bad["links"], bad["reason"], bad["origin"]), ([], "INVALID_ORIGIN", None))


class HubConfigTests(unittest.TestCase):
    def test_defaults_are_the_hosted_profile_on_noema_guru(self):
        from noema_orin.dashboard.operator_hub import OperatorHub

        hub = OperatorHub.from_env({})
        links = hub.links()
        self.assertEqual(links["profile"], "hosted")
        self.assertEqual(links["origin"], "https://noema.guru")
        self.assertIsNotNone(hub.probe)
        self.assertNotIn("studies", [link["id"] for link in links["links"]])

    def test_env_selects_origin_studies_and_disables_health(self):
        from noema_orin.dashboard.operator_hub import OperatorHub

        hub = OperatorHub.from_env({
            "NOEMA_DASHBOARD_HOSTED_ORIGIN": "https://staging.example.com",
            "NOEMA_DASHBOARD_ADMIN_STUDIES": "1",
            "NOEMA_DASHBOARD_HOSTED_HEALTH": "0",
        })
        ids = [link["id"] for link in hub.links()["links"]]
        self.assertIn("studies", ids)
        self.assertEqual(hub.links()["origin"], "https://staging.example.com")
        self.assertIsNone(hub.probe)
        self.assertEqual(hub.payload()["health"]["reason"], "DISABLED")

    def test_offline_or_invalid_config_never_contacts_the_hosted_origin(self):
        from noema_orin.dashboard.operator_hub import OperatorHub

        for env in ({"NOEMA_DASHBOARD_PROFILE": "offline-spark"},
                    {"NOEMA_DASHBOARD_HOSTED_ORIGIN": "http://noema.guru"}):
            with self.subTest(env=env):
                hub = OperatorHub.from_env(env)
                self.assertIsNone(hub.probe)
                self.assertEqual(hub.payload()["operator"]["links"], [])


class _FakeFetch:
    def __init__(self, responses):
        self.responses = responses
        self.calls: list[str] = []

    def __call__(self, url, timeout_s, max_bytes):
        self.calls.append(url)
        path = url.split("noema.guru", 1)[1]
        value = self.responses[path]
        if isinstance(value, Exception):
            raise value
        return value


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _ok(payload):
    return 200, json.dumps(payload).encode("utf-8")


LIVE_PAYLOAD = {
    "cycle": 24665, "sequence": 134405, "world_mode": "live", "world_status": "ACTIVE",
    "freshness": "live", "players_present": 0, "controllers": 1,
    "agents": [{"label": "Someone-Else", "room_id": "room.relay-quarter"}],
    "narrative": "third-party text", "recent_events": [{"actor": "x"}],
}


class ProbeTests(unittest.TestCase):
    def _probe(self, responses, **kw):
        from noema_orin.dashboard.operator_hub import HostedHealthProbe

        fetch = _FakeFetch(responses)
        clock = kw.pop("clock", _Clock())
        probe = HostedHealthProbe("https://noema.guru", fetch=fetch, clock=clock, wall=lambda: 1.7e9, **kw)
        return probe, fetch, clock

    def _responses(self):
        return {
            "/health": _ok({"status": "ok", "env": "production", "world_id": "world.perihelion-reach-3"}),
            "/ready": _ok({"ready": True, "play_blocked": False, "status": "ACTIVE",
                           "world": {"cycle": 24665, "sequence": 134405, "playable": True, "world_name": "x"}}),
            "/version": _ok({"env": "production", "official_client": "noema-client==0.3.7",
                             "worker_version_id": "d841ac46", "deployed_at": "2026-12-08T08:51:11Z",
                             "specs_git": "9ab9887a3732b7d7ae6dc6d298787ed7575b44bf", "secret_like": "nope"}),
            "/v1/watch/live": _ok(LIVE_PAYLOAD),
        }

    def test_reads_four_endpoints_labelled_telemetry_with_whitelisted_fields(self):
        probe, fetch, _ = self._probe(self._responses())
        out = probe.read()
        self.assertEqual(out["label"], "TELEMETRY")
        self.assertEqual(out["origin"], "https://noema.guru")
        self.assertEqual([c["path"] for c in out["checks"]], ["/health", "/ready", "/version", "/v1/watch/live"])
        self.assertTrue(all(c["status"] == "ok" for c in out["checks"]))
        by_path = {c["path"]: c for c in out["checks"]}
        self.assertEqual(by_path["/ready"]["fields"]["world.cycle"], 24665)
        self.assertNotIn("world.world_name", by_path["/ready"]["fields"])
        self.assertEqual(by_path["/version"]["fields"]["official_client"], "noema-client==0.3.7")
        self.assertNotIn("secret_like", by_path["/version"]["fields"])
        live = by_path["/v1/watch/live"]["fields"]
        self.assertEqual((live["cycle"], live["sequence"]), (24665, 134405))
        blob = json.dumps(out)
        for leaked in ("Someone-Else", "third-party text", "room.relay-quarter", "agents", "narrative"):
            self.assertNotIn(leaked, blob)
        self.assertEqual(len(fetch.calls), 4)

    def test_non_scalar_and_long_values_are_dropped(self):
        responses = self._responses()
        responses["/health"] = _ok({"status": {"nested": 1}, "env": "x" * 500, "world_id": "w"})
        probe, _, _ = self._probe(responses)
        fields = probe.read()["checks"][0]["fields"]
        self.assertEqual(fields, {"world_id": "w"})

    def test_results_are_cached_for_the_ttl(self):
        probe, fetch, clock = self._probe(self._responses(), ttl_s=60.0)
        probe.read()
        clock.now += 30
        second = probe.read()
        self.assertEqual(len(fetch.calls), 4)
        self.assertEqual(second["age_s"], 30.0)
        clock.now += 31
        probe.read()
        self.assertEqual(len(fetch.calls), 8)

    def test_failures_are_reported_per_endpoint(self):
        from noema_orin.dashboard.operator_hub import FetchError

        responses = self._responses()
        responses["/health"] = FetchError("timeout")
        responses["/ready"] = FetchError("http_error", 503)
        responses["/version"] = (200, b"{not json")
        responses["/v1/watch/live"] = FetchError("too_large", 200)
        probe, _, _ = self._probe(responses)
        statuses = [(c["status"], c.get("http_status")) for c in probe.read()["checks"]]
        self.assertEqual(statuses, [("timeout", None), ("http_error", 503), ("invalid_json", 200), ("too_large", 200)])

    def test_a_concurrent_read_does_not_wait_for_a_refresh_in_progress(self):
        from noema_orin.dashboard.operator_hub import HostedHealthProbe

        release = threading.Event()
        started = threading.Event()

        def slow_fetch(url, timeout_s, max_bytes):
            started.set()
            release.wait(5)
            return _ok({"status": "ok"})

        probe = HostedHealthProbe("https://noema.guru", fetch=slow_fetch)
        first = threading.Thread(target=probe.read)
        first.start()
        self.assertTrue(started.wait(2))
        t0 = time.monotonic()
        out = probe.read()
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertTrue(all(c["status"] == "pending" for c in out["checks"]))
        release.set()
        first.join(5)


class _Upstream(BaseHTTPRequestHandler):
    seen_headers: list[dict[str, str]] = []

    def log_message(self, *_a):
        return

    def do_GET(self):
        type(self).seen_headers.append({k.lower(): v for k, v in self.headers.items()})
        if self.path == "/slow":
            time.sleep(1.5)
            self._send(200, b'{"status":"ok"}')
        elif self.path == "/drip":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "400")
            self.end_headers()
            try:
                for _ in range(400):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.02)
            except OSError:
                return
        elif self.path == "/big":
            self._send(200, b'{"pad":"' + b"x" * 5000 + b'"}')
        elif self.path == "/big-chunked":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(b'{"pad":"' + b"x" * 5000 + b'"}')
            except OSError:
                return
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/fail":
            self._send(500, b"{}")
        else:
            self._send(200, b'{"status":"ok"}')

    def _send(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class BoundedFetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _Upstream)
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _status(self, path, timeout_s=5.0, max_bytes=1024):
        # Only the two deadline tests pass a short timeout. Everything else gets 5 s, so a busy CI runner cannot
        # turn an expected status into "timeout" (seen once on ubuntu-latest: /big read as ('timeout', None)).
        from noema_orin.dashboard.operator_hub import FetchError, bounded_fetch

        try:
            code, body = bounded_fetch(self.base + path, timeout_s, max_bytes)
        except FetchError as err:
            return err.status, err.http_status
        return "ok", code

    def test_plain_success(self):
        self.assertEqual(self._status("/health"), ("ok", 200))

    def test_slow_response_times_out(self):
        t0 = time.monotonic()
        self.assertEqual(self._status("/slow", timeout_s=0.4)[0], "timeout")
        self.assertLess(time.monotonic() - t0, 1.2)

    def test_a_dripping_body_is_cut_at_the_deadline(self):
        t0 = time.monotonic()
        self.assertEqual(self._status("/drip", timeout_s=0.4, max_bytes=4096)[0], "timeout")
        self.assertLess(time.monotonic() - t0, 1.5)

    def test_body_over_the_byte_limit_is_refused(self):
        self.assertEqual(self._status("/big"), ("too_large", 200))
        self.assertEqual(self._status("/big-chunked"), ("too_large", 200))

    def test_redirects_are_not_followed(self):
        self.assertEqual(self._status("/redirect"), ("http_error", 302))

    def test_server_error_is_reported(self):
        self.assertEqual(self._status("/fail"), ("http_error", 500))

    def test_connection_refused_is_unreachable(self):
        from noema_orin.dashboard.operator_hub import FetchError, bounded_fetch

        probe = socket_free_port()
        with self.assertRaises(FetchError) as ctx:
            bounded_fetch(f"http://127.0.0.1:{probe}/health", 0.5, 1024)
        self.assertEqual(ctx.exception.status, "unreachable")

    def test_no_credentials_are_sent_upstream(self):
        _Upstream.seen_headers.clear()
        self._status("/health")
        self.assertTrue(_Upstream.seen_headers)
        for headers in _Upstream.seen_headers:
            for name in headers:
                self.assertNotIn(name, ("authorization", "cookie"))
                self.assertFalse(name.startswith("x-noema"), name)


def socket_free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Reader:
    def cached_snapshot(self):
        return {"agents": []}


class _Hub:
    def payload(self):
        return {"operator": {"links": [{"id": "admin", "label": "Admin", "href": "https://noema.guru/admin"}],
                             "reason": None}, "health": {"label": "TELEMETRY", "checks": []}}


class ServerRouteTests(unittest.TestCase):
    def _serve(self, **kw):
        from noema_orin.dashboard.server import create_dashboard_server

        srv = create_dashboard_server(host="127.0.0.1", port=0, reader=_Reader(), controller=object(), **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_operator_route_needs_read_auth(self):
        base = self._serve(read_token="read-tok", operator_hub=_Hub())
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(base + "/api/operator", timeout=3)
        self.assertEqual(ctx.exception.code, 401)
        req = urllib.request.Request(base + "/api/operator", headers={"Authorization": "Bearer read-tok"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(body["operator"]["links"][0]["href"], "https://noema.guru/admin")
        self.assertEqual(body["health"]["label"], "TELEMETRY")

    def test_without_a_hub_the_route_says_not_configured(self):
        base = self._serve()
        with urllib.request.urlopen(base + "/api/operator", timeout=3) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(body["operator"], {"links": [], "reason": "NOT_CONFIGURED"})
        self.assertIsNone(body["health"])


class CspCompatibilityTests(unittest.TestCase):
    """The panel works under #392's CSP: the browser never contacts or frames the hosted origin."""

    def test_csp_still_confines_the_browser_to_self(self):
        from noema_orin.dashboard import server

        csp = server._CSP
        self.assertIn("connect-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("frame-src", csp)
        self.assertNotIn("noema.guru", csp)

    def test_ui_links_out_and_never_embeds(self):
        app_js = (STATIC / "app.js").read_text(encoding="utf-8")
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('apiGet("/api/operator")', app_js)
        self.assertIn('rel: "noopener noreferrer"', app_js)
        self.assertIn('target: "_blank"', app_js)
        for src in (app_js, index):
            self.assertNotIn("iframe", src.lower())
            self.assertNotIn("noema.guru", src)
        self.assertIn('id="tab-operator"', index)
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)[^>]*>", index), "inline script would break script-src 'self'")


class DashboardSigtermTests(unittest.TestCase):
    """systemd stops the dashboard with SIGTERM; it must exit promptly, not wait out TimeoutStopSec."""

    def test_sigterm_stops_the_dashboard_within_seconds(self):
        import os
        import signal
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "PYTHONPATH": str(REPO / "src"), "NOEMA_DASHBOARD_HOSTED_HEALTH": "0"}
            proc = subprocess.Popen(
                [sys.executable, "-m", "noema_orin.dashboard", "--host", "127.0.0.1", "--port", "0",
                 "--root", tmp, "--config-dir", tmp],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            )
            try:
                self.assertIn('"listening"', proc.stdout.readline())
                proc.send_signal(signal.SIGTERM)
                try:
                    code = proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.fail("dashboard did not exit within 5 s of SIGTERM")
                self.assertEqual(code, 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
