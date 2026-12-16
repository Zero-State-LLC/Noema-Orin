"""Official-client compatibility boundaries and credential-free loopback proof.

The strict identity helper qualifies candidate SDK source without enabling the
resident CLI. The loopback proof remains non-production and pinned to 0.3.2.
Neither interface authorizes live activation or grants world authority.
"""
from __future__ import annotations

import http.client
import json
import os
import tempfile
from typing import Mapping
from urllib.parse import urlsplit

SUPPORTED_CLIENT_VERSIONS = frozenset({"0.3.2", "0.3.3", "0.3.4", "0.3.5", "0.3.6", "0.3.7"})

_SELECTORS = (
    "NOEMA_TOKEN", "NOEMA_SERVER", "NOEMA_CONFIG_DIR", "NOEMA_WORLD_ID",
    "NOEMA_ADMIN_TOKEN", "XDG_CONFIG_HOME",
)


def prepare_rollout_runtime(client, adapter, **policy):
    """Source-only strict preparation, not installation or live CLI admission."""
    from .rollout_runtime import prepare

    return prepare(client, adapter, **policy)


def _read_scoped_observation(client, expected_scope):
    """Read once and verify the raw namespace before any context projection."""
    from .scope import PersistenceScope, require_scope

    scope = require_scope(expected_scope)
    if scope.profile != "hosted" or scope.protocol != "agent-protocol/v1":
        raise ValueError("unsupported hosted observation scope")
    observe = getattr(client, "observe_readonly", None)
    if not callable(observe):
        raise ValueError("official-client read-only observation capability required")
    observation = observe(require_identity=True, expected_genesis_id=scope.genesis_id)
    raw = getattr(observation, "raw", None)
    if not isinstance(raw, Mapping) or raw.get("identity_schema") != "noema.observation-identity/1":
        raise ValueError("supported authenticated observation identity required")
    for key in ("world_id", "genesis_id", "player_id", "controller_id", "profile", "protocol"):
        value = raw.get(key)
        if (not isinstance(value, str) or not value or len(value) > 256
                or value != value.strip() or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value)):
            raise ValueError("complete observed identity namespace required")
    for key in ("cycle", "sequence"):
        if type(raw.get(key)) is not int or raw[key] < 0:
            raise ValueError("invalid observation snapshot coordinates")
    # Validate BEFORE SDK context projection can drop conflicting raw aliases.
    PersistenceScope.from_canonical(
        raw, profile=scope.profile, protocol=scope.protocol,
        controller_id=scope.controller_id, expected=scope,
    )
    return scope, observation, raw


def read_authenticated_observation(client, expected_scope):
    """Qualify candidate SDK compatibility, without entering or opening stores.

    Authentication remains the official client's transport responsibility. This
    helper is not a portable identity proof and cannot authenticate an arbitrary
    dictionary. It intentionally does not enable the gated resident CLI.
    """
    from .scope import PersistenceScope

    scope, observation, raw = _read_scoped_observation(client, expected_scope)
    from noema_client.observations import prepare_context

    context = prepare_context(observation, [], client.policy)
    canonical = context["canonical"]
    PersistenceScope.from_canonical(
        canonical, profile=scope.profile, protocol=scope.protocol,
        controller_id=scope.controller_id, expected=scope,
    )
    for key in ("cycle", "sequence"):
        if type(canonical.get(key)) is not int or canonical[key] != raw[key]:
            raise ValueError("projected observation snapshot conflict")
    return context


def _loopback_http(origin: str):
    """Use HTTPConnection directly: urllib's redirect/proxy handlers are unsafe here."""
    port = urlsplit(origin).port

    def request(method, url, body=None, token=None, headers=None):
        parsed = urlsplit(url)
        if (parsed.scheme != "http" or parsed.netloc != f"127.0.0.1:{port}"
                or parsed.username or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("non-loopback client request refused")
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request_headers = {"content-type": "application/json", "accept": "application/json"}
        if token:
            request_headers["authorization"] = f"Bearer {token}"
        if headers:
            request_headers.update({k: v for k, v in headers.items() if v})
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request(method, parsed.path, body=payload, headers=request_headers)
            response = connection.getresponse()
            raw = response.read()
            result = json.loads(raw) if raw else {}
            if response.status >= 400:
                result["_http_status"] = response.status
            elif response.status >= 300:
                raise ValueError("redirect refused")
            return result
        finally:
            connection.close()

    return request


class OfficialLoopbackClient:
    """Translate the synthetic CommandClient seam into a real client on loopback."""

    def __init__(self, *, server: str, policy: object = None) -> None:
        parsed = urlsplit(server)
        if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
                or not parsed.port or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment
                or parsed.netloc != f"127.0.0.1:{parsed.port}"):
            raise ValueError("loopback HTTP origin with explicit port required")
        if any(os.environ.get(key) for key in _SELECTORS):
            raise ValueError("inherited NOEMA configuration is forbidden in loopback proof")
        from noema_client import NoemaClient, __version__
        if __version__ not in SUPPORTED_CLIENT_VERSIONS:  # D-126: v0.3.2 pin (d64f7cd)
            raise ValueError("unexpected official client version")
        self.server = server
        # Own the directory: accepting even an empty caller path could redirect
        # fixture credentials through a symlink or into a persistent home.
        self._config = tempfile.TemporaryDirectory(prefix="noema-orin-loopback-")
        try:
            self._client = NoemaClient(server=server, config_home=self._config.name,
                                       transport="http", http=_loopback_http(server), policy=policy)
        except BaseException:
            self._config.cleanup()
            raise
        self.submissions = 0
        self._prepared = False

    def prepare(self) -> None:
        discovery = self._client.discover()
        # The SDK uses the discovered command path after enrollment; refuse
        # a substituted origin or path before a fixture token is issued.
        # FakeNoema publishes http://fixture/v1/command as fixture metadata;
        # the SDK extracts only its path. The injected HTTP transport still
        # enforces the actual destination for every request.
        if discovery.command_uri not in {f"{self.server}/v1/command", "http://fixture/v1/command"}:
            raise ValueError("unexpected loopback command URI")
        # connect(auto_enter=True) already observes after ENTER_WORLD.
        self._client.connect()
        self._prepared = True

    def model_context(self):
        return self._client.model_context()

    def submit(self, proposal: Mapping[str, object]) -> object:
        if not self._prepared:
            raise RuntimeError("local official client not prepared")
        if (type(proposal) is not dict or set(proposal) != {"action", "target_id", "arguments"}
                or proposal["action"] != "LOOK" or proposal["target_id"] is not None
                or type(proposal["arguments"]) is not dict or proposal["arguments"]):
            raise ValueError("invalid local proof proposal")
        from noema_client import ActionProposal
        self.submissions += 1
        result = self._client.act(ActionProposal(action="LOOK", target_id=None, arguments={}))
        if result.ok is not True:
            raise RuntimeError("official client rejected local fake action")
        return result

    def close(self) -> None:
        try:
            self._client.close()
        finally:
            self._config.cleanup()
