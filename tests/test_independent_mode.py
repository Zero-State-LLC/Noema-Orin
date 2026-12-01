"""Regression tests for --independent-mode (PSR-1:66 per-resident isolation)."""
from __future__ import annotations

import contextlib
import http.server
import importlib.util
import io
import json
import os
import signal
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from noema_orin import memory_sync, planner
from noema_orin.persona import SEEDS
from noema_orin.players import main as players_main
from noema_orin.roles import (
    DENY_ALWAYS,
    DESTRUCTIVE_ADMIN_DENY,
    INDEPENDENT_INTERACTIVE_VERBS,
    ROLES,
    deny_list,
    role_for,
)

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


class IndependentModeUnitTests(unittest.TestCase):
    def test_six_resident_identities_preserved(self):
        expected = {
            "founder": "Aphelia",
            "quartermaster": "Tallow",
            "custodian": "Rivet",
            "archivist": "Vellum",
            "speaker": "Cantor",
            "surveyor": "Perigee",
        }
        for role, name in expected.items():
            self.assertEqual(SEEDS[role]["name"], name)

    def test_role_for_and_deny_list_independent_vs_legacy(self):
        # Legacy default unchanged
        self.assertEqual(deny_list(), DENY_ALWAYS)
        self.assertEqual(deny_list(independent_mode=True), DESTRUCTIVE_ADMIN_DENY)
        for verb in ("TRADE_PROPOSE", "CONTEST", "CONTEST_DECLARE", "CONTEST_WITHDRAW"):
            self.assertIn(verb, DENY_ALWAYS)
            self.assertNotIn(verb, DESTRUCTIVE_ADMIN_DENY)
        for destructive in ("ACCESS_POLICY", "ACCESS_GRANT", "ORG_EMERGENCY_DEFINE", "ORG_EMERGENCY_ACTIVATE", "ORG_MEMBER_REMOVE", "DISMANTLE"):
            self.assertIn(destructive, DESTRUCTIVE_ADMIN_DENY)

        for role in ("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor"):
            legacy = role_for(role)
            self.assertNotIn("TRADE_PROPOSE", legacy["allow"])
            self.assertNotIn("CONTEST", legacy["allow"])

            indep = role_for(role, independent_mode=True)
            for verb in INDEPENDENT_INTERACTIVE_VERBS:
                self.assertIn(verb, indep["allow"])
            self.assertFalse(set(indep["allow"]) & set(DESTRUCTIVE_ADMIN_DENY))

        # Operator maintenance remains tightly bounded even under independent_mode
        maint = role_for("maintenance", independent_mode=True)
        self.assertNotIn("TRADE_PROPOSE", maint["allow"])
        self.assertNotIn("CONTEST", maint["allow"])

    def test_planner_refine_allows_trade_agreements_in_independent_mode_only(self):
        canon = {"players_here": [{"player_id": "p.other", "handle": "Other"}], "organizations": []}
        opts = [
            {"action": "AGREEMENT_FORM", "target_id": "p.other", "raw": {"agreement_type": "trade", "player_id": "p.other"}},
            {"action": "AGREEMENT_FORM", "target_id": "p.other", "raw": {"agreement_type": "access", "player_id": "p.other"}},
            {"action": "TRADE_PROPOSE", "target_id": "p.other", "raw": {}},
        ]
        legacy_out = [o["action"] for o in planner.refine(opts, canon, set())]
        self.assertEqual(legacy_out, ["TRADE_PROPOSE"])  # trade agreement dropped in legacy

        indep_out = planner.refine(opts, canon, set(), independent_mode=True)
        self.assertEqual([o["action"] for o in indep_out], ["AGREEMENT_FORM", "TRADE_PROPOSE"])
        self.assertEqual(indep_out[0]["raw"]["agreement_type"], "trade")  # access still blocked

    def test_memory_sync_disabled_under_independent_mode(self):
        hits = []

        class _Trap(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                hits.append(self.path)
                self.send_response(500)
                self.end_headers()

            def log_message(self, *_a):
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Trap)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as d:
                root = Path(d)
                (root / "m03" / "mind").mkdir(parents=True)
                out = io.StringIO()
                with mock.patch.dict(
                    os.environ,
                    {
                        "MEMORY_SYNC_URL": f"http://127.0.0.1:{srv.server_address[1]}",
                        "MEMORY_SYNC_TOKEN": "trap-tok",
                    },
                ), contextlib.redirect_stdout(out):
                    rc = memory_sync.main(["--root", str(root), "--independent-mode"])
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads(out.getvalue().strip())["status"], "DISABLED_INDEPENDENT_MODE")
                self.assertEqual(hits, [])
                self.assertFalse((root / "shared" / "map.db").exists())
        finally:
            srv.shutdown()
            srv.server_close()

    def test_agency_phase2_guard_remains_fail_closed_with_independent_mode(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = players_main(["--member", "m01", "--agency-phase2", "--independent-mode"])
        self.assertEqual(rc, 4)
        self.assertEqual(json.loads(out.getvalue().strip())["status"], "AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED")


@unittest.skipUnless(_HAS_CLIENT, "requires noema_client")
class IndependentModeClientTests(unittest.TestCase):
    def test_build_policy_independent_vs_legacy(self):
        from noema_orin.players import build_policy

        legacy = build_policy("custodian")
        self.assertFalse(legacy.allow_trade)
        self.assertFalse(legacy.allow_trade_p2p)
        self.assertFalse(legacy.allow_contest)
        self.assertFalse(legacy.allow_contest_declare)
        self.assertIn("TRADE_PROPOSE", legacy.denied_actions)
        self.assertIn("CONTEST", legacy.denied_actions)

        indep = build_policy("custodian", independent_mode=True)
        self.assertTrue(indep.allow_trade)
        self.assertTrue(indep.allow_trade_p2p)
        self.assertTrue(indep.allow_contest)
        self.assertTrue(indep.allow_contest_declare)
        self.assertFalse(indep.allow_access)
        self.assertNotIn("TRADE_PROPOSE", indep.denied_actions)
        self.assertNotIn("CONTEST", indep.denied_actions)
        self.assertIn("DISMANTLE", indep.denied_actions)
        self.assertIn("ACCESS_POLICY", indep.denied_actions)
        self.assertIn("TRADE_PROPOSE", indep.allowed_actions)
        self.assertIn("CONTEST", indep.allowed_actions)
        # Verify real ClientPolicy.permits() accepts interactive P2P trade & contests while blocking destructive ops.
        self.assertTrue(indep.permits("TRADE", phase="propose"))
        self.assertTrue(indep.permits("TRADE", phase="accept"))
        self.assertTrue(indep.permits("CONTEST"))
        self.assertTrue(indep.permits("CONTEST_DECLARE"))
        self.assertFalse(indep.permits("DISMANTLE"))
        self.assertFalse(indep.permits("ACCESS_POLICY"))
        self.assertFalse(indep.permits("ORG_EMERGENCY_ACTIVATE"))
        self.assertFalse(indep.permits("ORG_MEMBER_REMOVE"))
        self.assertFalse(legacy.permits("TRADE", phase="propose"))
        self.assertFalse(legacy.permits("CONTEST"))
        self.assertFalse(legacy.permits("CONTEST_DECLARE"))

        maint = build_policy("maintenance", independent_mode=True)
        self.assertFalse(maint.allow_trade)
        self.assertFalse(maint.allow_contest)

    def test_adapter_independent_mode_skips_leases_and_memory_sync_and_allows_trade(self):
        from noema_client.types import ActionProposal
        from noema_orin.orin_adapter import OrinAdapter, _cloud_call, reflect

        class _TrapMap:
            def __init__(self):
                self.claim_calls = 0

            def claim_target(self, *_a, **_kw):
                self.claim_calls += 1
                return True

        adapter = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="fixture", brief="fixture")
        adapter.independent_mode = True
        adapter.world_map = _TrapMap()
        adapter.self_id = "player.Rivet-Custodian"
        adapter.allowed = frozenset(role_for("custodian", independent_mode=True)["allow"])

        obs = {
            "sequence": 12,
            "self": "player.Rivet-Custodian",
            "location": {"room_id": "room.exchange", "entities": []},
            "resources": {"energy": 10, "storage": 10},
            "affordances": [{"action": "TRADE_PROPOSE", "operation": "TRADE_PROPOSE", "target_id": "player.peer", "available": True}],
        }
        # 1. Lease guard bypassed cleanly when independent_mode=True
        with mock.patch.object(adapter, "_menu", return_value=[]), \
                mock.patch.object(adapter, "_plan", return_value=ActionProposal(action="REPAIR", target_id="entity.relay")):
            prop = adapter.decide({"canonical": obs})
        self.assertEqual(prop.action, "REPAIR")
        self.assertEqual(adapter.world_map.claim_calls, 0)

        # 2. Menu includes TRADE_PROPOSE in independent mode
        menu = adapter._menu({"canonical": obs})
        self.assertIn("TRADE_PROPOSE", [o["action"] for o in menu])

        # 3. _chat_unadmitted and reflect never call _cloud_call / MEMORY_SYNC_URL
        with mock.patch.dict(os.environ, {"MEMORY_SYNC_URL": "https://sync.invalid", "MEMORY_SYNC_TOKEN": "tok", "NOEMA_DECIDE_LOCAL_FALLBACK": "0"}), \
                mock.patch("noema_orin.orin_adapter._cloud_call", side_effect=AssertionError("must not call memory_sync")):
            self.assertEqual(adapter._chat_unadmitted("sys", "user"), {})
            self.assertIsNone(reflect(adapter, {"name": "Rivet", "role": "custodian"}, [], dossier=None))

        with mock.patch.dict(os.environ, {"MEMORY_SYNC_URL": "https://sync.invalid", "MEMORY_SYNC_TOKEN": "tok", "NOEMA_INDEPENDENT_MODE": "1"}):
            self.assertIsNone(_cloud_call("/chat", "sys", "user"))

    def test_players_main_independent_mode_isolated_end_to_end(self):
        import noema_client.client as client_mod
        from noema_client.config import StoredCredential
        from noema_client.types import CommandResult

        sync_hits = []

        class _TrapSync(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                sync_hits.append(self.path)
                self.send_response(500)
                self.end_headers()

            def log_message(self, *_a):
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TrapSync)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        killers = []
        observed_policies = []
        seen_commands = []

        class Gateway:
            def send_command(self, command, arguments=None, **_kw):
                cmd = str(command).upper()
                seen_commands.append(cmd)
                if cmd == "OBSERVE" and not killers:
                    killers.append(threading.Timer(0.4, os.kill, (os.getpid(), signal.SIGTERM)))
                    killers[-1].start()
                if cmd in ("ENTER_WORLD", "OBSERVE"):
                    return CommandResult(
                        ok=True,
                        observation={
                            "sequence": len(seen_commands),
                            "self": "player.Rivet-Custodian",
                            "world_status": "ACTIVE",
                            "location": {"room_id": "room.exchange", "exits": [], "entities": []},
                            "resources": {"energy": 10, "storage": 10},
                            "affordances": [{"action": "WAIT", "operation": "WAIT", "available": True}],
                        },
                        error=None,
                        settled=True,
                        http_status=200,
                        failure=None,
                        idempotency_key="k",
                        request_id="r",
                        world_status="ACTIVE",
                    )
                return CommandResult(
                    ok=True,
                    observation={
                        "sequence": len(seen_commands),
                        "self": "player.Rivet-Custodian",
                        "world_status": "ACTIVE",
                        "location": {"room_id": "room.exchange", "exits": [], "entities": []},
                        "resources": {"energy": 10, "storage": 10},
                        "affordances": [],
                    },
                    error=None,
                    settled=True,
                    http_status=200,
                    failure=None,
                    idempotency_key="k",
                    request_id="r",
                    world_status="ACTIVE",
                )

            def close(self):
                return None

        class Client(client_mod.NoemaClient):
            def __init__(self, **kw):
                super().__init__("https://example.invalid", **kw)
                observed_policies.append(self.policy)
                self._credential = StoredCredential(access_token="test-token")
                self._gateway = Gateway()

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "roles.tsv").write_text("m01\tfounder\nm03\tcustodian\n")
            # Even if shared/home_org exists from an older layout, --independent-mode must ignore it
            # and must never create shared/map.db or shared/cohort.tsv.
            (root / "shared").mkdir()
            (root / "shared" / "home_org").write_text("org.legacy.house\n")

            previous_handler = signal.getsignal(signal.SIGTERM)
            pinned = planner.PINNED_HOME
            planner.PINNED_HOME = "org.stale"
            out = io.StringIO()
            sync_url = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                with mock.patch.dict(
                    os.environ,
                    {
                        "NOEMA_LLM_BASE": "http://127.0.0.1:9/v1",
                        "MEMORY_SYNC_URL": sync_url,
                        "MEMORY_SYNC_TOKEN": "trap-token",
                    },
                ), mock.patch.object(client_mod, "NoemaClient", Client), \
                        mock.patch("noema_orin.memory.WorldMap", side_effect=AssertionError("must never instantiate WorldMap")), \
                        contextlib.redirect_stdout(out):
                    rc = players_main([
                        "--member", "m03",
                        "--root", str(root),
                        "--session-seconds", "0.2",
                        "--cooldown", "0.2",
                        "--turn-gap", "8",
                        "--independent-mode",
                    ])
                    # Env restored cleanly upon exit from players_main before patch.dict unwinds
                    self.assertEqual(os.environ.get("MEMORY_SYNC_URL"), sync_url)
                    self.assertIsNone(os.environ.get("NOEMA_INDEPENDENT_MODE"))
            finally:
                for k in killers:
                    k.join()
                srv.shutdown()
                srv.server_close()
                signal.signal(signal.SIGTERM, previous_handler)
                observed_pinned = planner.PINNED_HOME
                planner.PINNED_HOME = pinned

            self.assertEqual(rc, 0)
            self.assertIsNone(observed_pinned)
            self.assertEqual(sync_hits, [])
            self.assertFalse((root / "shared" / "map.db").exists())
            self.assertFalse((root / "shared" / "cohort.tsv").exists())
            self.assertTrue((root / "m03" / "mind" / "memory.db").exists())
            self.assertTrue((root / "m03" / "mind" / "outcome-journal.json").exists())
            self.assertEqual(len(observed_policies), 1)
            self.assertTrue(observed_policies[0].allow_trade)
            self.assertTrue(observed_policies[0].allow_contest)
            self.assertNotIn("TRADE_PROPOSE", observed_policies[0].denied_actions)
            self.assertIn("DISMANTLE", observed_policies[0].denied_actions)

            lines = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{")]
            stagger_line = next(x for x in lines if "stagger_offset_s" in x)
            self.assertTrue(stagger_line["independent_mode"])
            self.assertEqual(stagger_line["stagger_offset_s"], 0.0)


if __name__ == "__main__":
    unittest.main()
