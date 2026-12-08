"""Operator hub for the dashboard (T-10, #403; SPEC-DASHBOARD.md v1 amendment, D-128).

Two read-only pieces:

* **Operator links.** Link-out targets for the hosted admin pages, built from the active profile's
  configured hosted origin. Every hosted HTML page is served with ``X-Frame-Options: DENY`` and
  ``frame-ancestors 'none'``, and the Admin JWT lives in the operator browser, so the dashboard only
  links out: it never frames, proxies or holds an Admin page or token (D-010). The offline profile
  gets no links.
* **Hosted health strip.** The daemon itself fetches ``/health``, ``/ready``, ``/version`` and
  ``/v1/watch/live`` with no credentials, no redirects, a per-fetch deadline, a byte cap and a cache.
  Only whitelisted scalar fields are kept, so no other Player's content reaches the dashboard. The
  result is ``TELEMETRY``, not canonical evidence.
"""

from __future__ import annotations

import ipaddress
import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

TELEMETRY = "TELEMETRY"
DEFAULT_HOSTED_ORIGIN = "https://noema.guru"
HOSTED_PROFILE = "hosted"
OFFLINE_PROFILE = "offline-spark"

_LINKS = (
    ("admin", "Admin console", "/admin"),
    ("agent_watch", "Agent watch", "/admin#agent-watch"),
    ("connect", "Connect", "/connect"),
    ("watch", "Watch", "/watch"),
)
_STUDIES_LINK = ("studies", "Admin studies", "/admin/studies")

# Each endpoint keeps only these fields; nested keys are flattened as ``parent.child``.
HEALTH_FIELDS: dict[str, tuple[str, ...]] = {
    "/health": ("status", "env", "stage", "protocol_version", "world_id"),
    "/ready": ("ready", "play_blocked", "code", "status", "settlement_health",
               "world.cycle", "world.sequence", "world.playable"),
    "/version": ("env", "protocol_version", "worker_version_id", "deployed_at", "official_client", "specs_git"),
    "/v1/watch/live": ("cycle", "sequence", "world_mode", "world_status", "freshness",
                       "players_present", "controllers"),
}
_MAX_FIELD_CHARS = 120
_LOOPBACK_NAMES = ("localhost",)


def _is_loopback(host: str) -> bool:
    if host in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalize_origin(raw: object) -> str:
    """Return ``scheme://host[:port]`` or raise ValueError.

    https only, except plain http on a loopback host (local development). No credentials, path,
    query or fragment: the links append their own paths.
    """
    if not isinstance(raw, str):
        raise ValueError("origin must be a string")
    text = raw.strip()
    parts = urlsplit(text)
    if parts.scheme not in ("https", "http"):
        raise ValueError("origin must be https")
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError("origin needs a host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("origin must not carry credentials")
    if parts.path not in ("", "/") or parts.query or parts.fragment or "?" in text or "#" in text:
        raise ValueError("origin must not carry a path, query or fragment")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("invalid port") from exc
    if parts.scheme == "http" and not _is_loopback(host):
        raise ValueError("plain http is allowed only on loopback")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc = f"{netloc}:{port}"
    return f"{parts.scheme}://{netloc}"


def operator_links(profile: str, origin: object, *, studies: bool) -> dict[str, Any]:
    """Link-out targets for one profile; fails closed to no links with a reason code."""
    if profile == OFFLINE_PROFILE:
        return {"profile": profile, "origin": None, "links": [], "reason": "OFFLINE_PROFILE"}
    if profile != HOSTED_PROFILE:
        return {"profile": profile, "origin": None, "links": [], "reason": "INVALID_PROFILE"}
    try:
        base = normalize_origin(origin)
    except ValueError:
        return {"profile": profile, "origin": None, "links": [], "reason": "INVALID_ORIGIN"}
    specs = _LINKS + ((_STUDIES_LINK,) if studies else ())
    links = [{"id": ident, "label": label, "href": base + path} for ident, label, path in specs]
    return {"profile": profile, "origin": base, "links": links, "reason": None}


class FetchError(Exception):
    """A classified fetch failure: timeout, unreachable, http_error or too_large."""

    def __init__(self, status: str, http_status: int | None = None) -> None:
        super().__init__(status)
        self.status = status
        self.http_status = http_status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        return None  # urllib then raises HTTPError(code): the origin is fixed, never followed elsewhere


_OPENER = urllib.request.build_opener(_NoRedirect)
_REQUEST_HEADERS = {"Accept": "application/json", "User-Agent": "noema-orin-dashboard"}


def _is_timeout(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError)


def bounded_fetch(url: str, timeout_s: float, max_bytes: int) -> tuple[int, bytes]:
    """GET ``url`` with no credentials and no redirects, within a deadline and a byte cap.

    The deadline covers the whole body, so a server that drips bytes is cut off too. A single
    socket read can still block for up to ``timeout_s``, so the worst case is about twice it.
    """
    deadline = time.monotonic() + timeout_s
    req = urllib.request.Request(url, headers=_REQUEST_HEADERS, method="GET")
    try:
        resp = _OPENER.open(req, timeout=timeout_s)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise FetchError("http_error", exc.code) from None
    except (urllib.error.URLError, OSError) as exc:
        raise FetchError("timeout" if _is_timeout(exc) else "unreachable") from None
    with resp:
        status = int(resp.status)
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise FetchError("too_large", status)
        chunks: list[bytes] = []
        total = 0
        while True:
            if time.monotonic() >= deadline:
                raise FetchError("timeout", status)
            try:
                chunk = resp.read1(min(8192, max_bytes + 1 - total))
            except (OSError, ValueError) as exc:
                raise FetchError("timeout" if _is_timeout(exc) else "unreachable", status) from None
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise FetchError("too_large", status)
        if time.monotonic() > deadline:
            raise FetchError("timeout", status)
        return status, b"".join(chunks)


def _scalar(value: Any) -> bool:
    if isinstance(value, str):
        return len(value) <= _MAX_FIELD_CHARS
    return value is None or isinstance(value, (bool, int, float))


def _pick_fields(payload: Any, names: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(payload, dict):
        return out
    for name in names:
        node: Any = payload
        for part in name.split("."):
            node = node.get(part, _MISSING) if isinstance(node, dict) else _MISSING
        if node is not _MISSING and _scalar(node):
            out[name] = node
    return out


_MISSING = object()

Fetch = Callable[[str, float, int], "tuple[int, bytes]"]


class HostedHealthProbe:
    """Read-only, cached, bounded health strip for one hosted origin."""

    PATHS = tuple(HEALTH_FIELDS)

    def __init__(
        self,
        origin: str,
        *,
        fetch: Fetch | None = None,
        timeout_s: float = 5.0,
        max_bytes: int = 65_536,
        ttl_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.origin = normalize_origin(origin)
        self._fetch = fetch or bounded_fetch
        self.timeout_s = float(timeout_s)
        self.max_bytes = int(max_bytes)
        self.ttl_s = float(ttl_s)
        self._clock = clock
        self._wall = wall
        self._state = threading.Lock()
        self._refreshing = threading.Lock()
        self._result: dict[str, Any] | None = None
        self._fetched_at = 0.0

    def _envelope(self, checks: list[dict[str, Any]], read_at: float | None) -> dict[str, Any]:
        return {"label": TELEMETRY, "origin": self.origin, "read_at": read_at, "age_s": None, "checks": checks}

    def _cached(self, now: float) -> dict[str, Any] | None:
        with self._state:
            if self._result is None:
                return None
            out = dict(self._result)
            out["age_s"] = round(now - self._fetched_at, 1)
            return out

    def _check(self, path: str) -> dict[str, Any]:
        started = self._clock()
        check: dict[str, Any] = {"path": path, "status": "ok", "http_status": None, "latency_ms": None, "fields": {}}
        try:
            code, body = self._fetch(self.origin + path, self.timeout_s, self.max_bytes)
        except FetchError as err:
            check.update(status=err.status, http_status=err.http_status)
            return check
        check["http_status"] = code
        check["latency_ms"] = round((self._clock() - started) * 1000.0, 1)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            check["status"] = "invalid_json"
            return check
        if not 200 <= int(code) < 300:
            check["status"] = "http_error"
        check["fields"] = _pick_fields(payload, HEALTH_FIELDS[path])
        return check

    def read(self) -> dict[str, Any]:
        now = self._clock()
        cached = self._cached(now)
        if cached is not None and cached["age_s"] < self.ttl_s:
            return cached
        if not self._refreshing.acquire(blocking=False):
            # Another request thread is already fetching: answer now with what we have.
            return cached or self._envelope([{"path": p, "status": "pending"} for p in self.PATHS], None)
        try:
            checks = [self._check(path) for path in self.PATHS]
            result = self._envelope(checks, round(self._wall(), 2))
            with self._state:
                self._result = result
                self._fetched_at = self._clock()
        finally:
            self._refreshing.release()
        return self._cached(self._clock()) or result


def _flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = str(env.get(name, "")).strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


class OperatorHub:
    """Links plus the health strip, configured once at dashboard start."""

    def __init__(self, *, profile: str, origin: str, studies: bool, probe: HostedHealthProbe | None,
                 health_reason: str | None = None) -> None:
        self.profile = profile
        self.origin = origin
        self.studies = studies
        self.probe = probe
        self._health_reason = health_reason

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "OperatorHub":
        env = os.environ if env is None else env
        profile = str(env.get("NOEMA_DASHBOARD_PROFILE", HOSTED_PROFILE)).strip() or HOSTED_PROFILE
        origin = str(env.get("NOEMA_DASHBOARD_HOSTED_ORIGIN", DEFAULT_HOSTED_ORIGIN)).strip() or DEFAULT_HOSTED_ORIGIN
        studies = _flag(env, "NOEMA_DASHBOARD_ADMIN_STUDIES", False)
        links = operator_links(profile, origin, studies=studies)
        probe = None
        reason = links["reason"]
        if reason is None:
            if _flag(env, "NOEMA_DASHBOARD_HOSTED_HEALTH", True):
                probe = HostedHealthProbe(links["origin"])
            else:
                reason = "DISABLED"
        return cls(profile=profile, origin=origin, studies=studies, probe=probe, health_reason=reason)

    def links(self) -> dict[str, Any]:
        return operator_links(self.profile, self.origin, studies=self.studies)

    def payload(self) -> dict[str, Any]:
        if self.probe is not None:
            health: dict[str, Any] = self.probe.read()
        else:
            health = {"label": TELEMETRY, "origin": None, "read_at": None, "age_s": None, "checks": [],
                      "reason": self._health_reason or "DISABLED"}
        return {"operator": self.links(), "health": health}
