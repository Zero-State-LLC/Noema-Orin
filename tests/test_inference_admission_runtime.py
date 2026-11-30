"""Actual adapter admission integration. No network, credentials or live world."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

SDK = importlib.util.find_spec("noema_client") is not None


class AdmissionRuntimeBoundary(unittest.TestCase):
    def test_all_backends_are_behind_one_admitted_body(self):
        from noema_orin.orin_adapter import OrinAdapter
        self.assertTrue(callable(getattr(OrinAdapter, "_chat_unadmitted", None)),
                        "_chat must wrap one admitted body, not gate individual fallbacks")


@unittest.skipUnless(SDK, "official noema-client integration profile")
class InferenceAdmissionRuntime(unittest.TestCase):
    def setUp(self):
        from noema_orin.orin_adapter import OrinAdapter
        self.assertTrue(callable(getattr(OrinAdapter, "_chat_unadmitted", None)),
                        "admitted runtime boundary must exist before backend tests")
        self.network_guard = patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden in fixture"))
        self.network_guard.start()
        self.addCleanup(self.network_guard.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    @staticmethod
    def close(adapter):
        for name in ("memory", "world_map"):
            store = getattr(adapter, name, None)
            if store is not None:
                store.close()

    def adapter(self, controller="fixture.controller.a", *, profile="hosted", world="fixture.world",
                bind=True, cleanup=True):
        from noema_orin.orin_adapter import OrinAdapter
        adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture", timeout=120)
        adapter.configure_phase2(root=self.root, mind=self.root / controller / "mind",
                                 controller_id=controller, profile=profile, protocol="fixture.v1")
        adapter.stop = threading.Event()
        if cleanup:
            self.addCleanup(self.close, adapter)
        if bind:
            self.assertTrue(adapter._bind_phase2({"self": controller + ".player", "world_id": world,
                                                "genesis_id": "fixture.genesis", "sequence": 10}))
        return adapter

    @staticmethod
    def active(adapter):
        return adapter.world_map.db.execute(
            "SELECT count(*) FROM orin_admission_v1 WHERE active=1").fetchone()[0]

    def test_configure_pressure_is_unknown_and_gate_uses_existing_scoped_connection(self):
        from noema_orin.admission import SQLiteAdmission
        adapter = self.adapter()
        self.assertIsNone(adapter.resource_pressure)
        self.assertIsInstance(adapter.inference_admission, SQLiteAdmission)
        self.assertIs(adapter.world_map.db, adapter.inference_admission.db)
        self.assertEqual(adapter.world_map.scope, adapter.persistence_scope)
        # Existing sequential backend caps are 15 + 20 + 20 nominal seconds.
        # This is not a claim of a hard total deadline under a slow peer.
        self.assertGreater(adapter.inference_admission.lease_seconds, 55)
        self.assertLessEqual(adapter.inference_admission.lease_seconds, 300)

    def test_missing_scope_gate_pressure_and_saturation_never_call_any_backend(self):
        for kind in ("scope", "gate", "missing_pressure", "saturated", "nan", "bool", "invalid"):
            with self.subTest(kind=kind):
                adapter = self.adapter(controller="fixture." + kind)
                adapter.resource_pressure = 0
                if kind == "scope":
                    adapter.persistence_scope = None
                elif kind == "gate":
                    adapter.inference_admission = None
                else:
                    adapter.resource_pressure = {"missing_pressure": None, "saturated": 1,
                                                "nan": float("nan"), "bool": True,
                                                "invalid": "unknown"}[kind]
                with patch.object(adapter, "_chat_unadmitted", return_value={"forbidden": True}) as body, \
                     patch("noema_orin.llm_client.call_llama_server") as local, \
                     patch("noema_orin.orin_adapter._cloud_call") as cloud:
                    with self.assertRaises(RuntimeError):
                        adapter._chat("fixture-system", "fixture-user")
                body.assert_not_called()
                local.assert_not_called()
                cloud.assert_not_called()

    def test_release_finally_on_body_exception_and_success(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        def fail(*args, **kwargs):
            self.assertEqual(self.active(adapter), 1)
            raise RuntimeError("fixture backend failed")
        with patch.object(adapter, "_chat_unadmitted", side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, "fixture backend failed"):
                adapter._chat("s", "u")
        self.assertEqual(self.active(adapter), 0)
        with patch.object(adapter, "_chat_unadmitted", return_value={"result": "fixture"}) as body:
            self.assertEqual(adapter._chat("s", "u", num_predict=99, tier="escalate",
                                           response_format={"type": "json_object"}), {"result": "fixture"})
            body.assert_called_once()
            self.assertEqual(body.call_args.kwargs["num_predict"], 99)
            self.assertEqual(body.call_args.kwargs["tier"], "escalate")
            self.assertEqual(body.call_args.kwargs["response_format"], {"type": "json_object"})
        self.assertEqual(self.active(adapter), 0)

    def test_two_actual_adapters_contend_without_denied_fallback_or_retry_flood(self):
        entered, finish = threading.Event(), threading.Event()
        errors, results, worker_paths = [], [], []
        def worker():
            adapter = None
            try:
                # SQLite connections are created and used on their owning thread.
                adapter = self.adapter("fixture.worker", cleanup=False)
                adapter.resource_pressure = 0
                worker_paths.append(adapter.world_map.db.execute("PRAGMA database_list").fetchone()[2])
                def body(*args, **kwargs):
                    entered.set()
                    if not finish.wait(5):
                        raise AssertionError("test owner was not released")
                    return {"owner": "fixture"}
                adapter._chat_unadmitted = body
                results.append(adapter._chat("s", "u"))
            except BaseException as exc:
                errors.append(exc)
                entered.set()
            finally:
                if adapter is not None:
                    self.close(adapter)
        thread = threading.Thread(target=worker)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            self.assertEqual(errors, [])
            contender = self.adapter("fixture.contender")
            contender.resource_pressure = 0
            self.assertEqual(worker_paths[0], contender.world_map.db.execute("PRAGMA database_list").fetchone()[2])
            with patch.object(contender, "_chat_unadmitted", return_value={"bypass": True}) as body:
                for _ in range(3):
                    with self.assertRaises(RuntimeError):
                        contender._chat("s", "u")
                body.assert_not_called()
            # Stable Controller/turn request identity leaves exactly one waiting row.
            self.assertEqual(contender.world_map.db.execute(
                "SELECT count(*) FROM orin_admission_v1 WHERE active=0").fetchone()[0], 1)
        finally:
            finish.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results, [{"owner": "fixture"}])
        with patch.object(contender, "_chat_unadmitted", return_value={"next": True}):
            self.assertEqual(contender._chat("s", "u"), {"next": True})
        self.assertEqual(self.active(contender), 0)

    def test_world_and_profile_admission_do_not_share_capacity(self):
        for changes in ({"profile": "isolated-fixture"}, {"world": "fixture.other-world"}):
            with self.subTest(changes=changes):
                first = self.adapter("fixture.first")
                second = self.adapter("fixture.second", **changes)
                first.resource_pressure = second.resource_pressure = 0
                first_path = first.world_map.db.execute("PRAGMA database_list").fetchone()[2]
                second_path = second.world_map.db.execute("PRAGMA database_list").fetchone()[2]
                self.assertNotEqual(first_path, second_path)
                def nested(*args, **kwargs):
                    self.assertEqual(self.active(first), 1)
                    with patch.object(second, "_chat_unadmitted", return_value={"other": True}):
                        self.assertEqual(second._chat("s", "u"), {"other": True})
                    return {"first": True}
                with patch.object(first, "_chat_unadmitted", side_effect=nested):
                    self.assertEqual(first._chat("s", "u"), {"first": True})
                self.assertEqual(self.active(first), 0)
                self.assertEqual(self.active(second), 0)

    def test_sigterm_style_event_stops_before_backend_and_does_not_leave_active_lease(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        adapter.stop.set()  # Same event contract used by the process signal handler.
        with patch.object(adapter, "_chat_unadmitted", return_value={"forbidden": True}) as body:
            with self.assertRaises(RuntimeError):
                adapter._chat("s", "u")
            body.assert_not_called()
        self.assertEqual(self.active(adapter), 0)

    def test_all_actual_backend_fallbacks_share_one_active_lease(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        stages = []
        def local(**kwargs):
            self.assertEqual(self.active(adapter), 1)
            stages.append("local")
            return None if len(stages) == 1 else {"fallback": "fixture"}
        def cloud(*args, **kwargs):
            self.assertEqual(self.active(adapter), 1)
            stages.append("cloud")
            return None
        with patch.dict("os.environ", {"NOEMA_INFERENCE_MODE": "local_first", "NOEMA_DECIDE_LOCAL_FALLBACK": "1", "MEMORY_SYNC_URL": ""}), \
             patch("noema_orin.llm_client.call_llama_server", side_effect=local), \
             patch("noema_orin.orin_adapter._cloud_call", side_effect=cloud):
            self.assertEqual(adapter._chat("s", "u"), {"fallback": "fixture"})
        self.assertEqual(stages, ["local", "cloud", "local"])
        self.assertEqual(self.active(adapter), 0)

    def test_stop_between_local_and_cloud_does_not_start_fallback(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        def local(**kwargs):
            adapter.stop.set()
            return None
        with patch.dict("os.environ", {"NOEMA_INFERENCE_MODE": "local_first", "NOEMA_DECIDE_LOCAL_FALLBACK": "1"}), \
             patch("noema_orin.llm_client.call_llama_server", side_effect=local) as local_call, \
             patch("noema_orin.orin_adapter._cloud_call") as cloud:
            with self.assertRaises(RuntimeError):
                adapter._chat("s", "u")
            self.assertEqual(local_call.call_count, 1)
            cloud.assert_not_called()
        self.assertEqual(self.active(adapter), 0)

    def test_legacy_disabled_path_keeps_unadmitted_compatibility(self):
        from noema_orin.orin_adapter import OrinAdapter
        adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        self.assertFalse(adapter.phase2_enabled)
        with patch.object(adapter, "_chat_unadmitted", return_value={"legacy": True}) as body:
            self.assertEqual(adapter._chat("s", "u"), {"legacy": True})
            body.assert_called_once()

    def test_stop_after_cloud_failure_never_starts_local_fallback(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        def cloud(*args, **kwargs):
            self.assertEqual(self.active(adapter), 1)
            adapter.stop.set()
            return None
        with patch.dict("os.environ", {"NOEMA_INFERENCE_MODE": "cloud_first", "NOEMA_DECIDE_LOCAL_FALLBACK": "1", "MEMORY_SYNC_URL": ""}), \
             patch("noema_orin.orin_adapter._cloud_call", side_effect=cloud) as cloud_call, \
             patch("noema_orin.llm_client.call_llama_server") as local:
            with self.assertRaises(RuntimeError):
                adapter._chat("s", "u")
            cloud_call.assert_called_once()
            local.assert_not_called()
        self.assertEqual(self.active(adapter), 0)

    def test_application_transaction_denial_does_not_commit_or_call_backend(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        db = adapter.world_map.db
        db.execute("BEGIN IMMEDIATE")
        try:
            with patch.object(adapter, "_chat_unadmitted", return_value={"forbidden": True}) as body:
                with self.assertRaises(RuntimeError):
                    adapter._chat("s", "u")
                body.assert_not_called()
            self.assertTrue(db.in_transaction)
        finally:
            db.rollback()
        self.assertEqual(self.active(adapter), 0)

    def test_same_adapter_reentrant_call_cannot_reuse_one_lease_for_two_bodies(self):
        adapter = self.adapter()
        adapter.resource_pressure = 0
        def outer(*args, **kwargs):
            self.assertEqual(self.active(adapter), 1)
            with patch.object(adapter, "_chat_unadmitted", return_value={"forbidden": True}) as inner:
                with self.assertRaises(RuntimeError):
                    adapter._chat("nested-system", "nested-user")
                inner.assert_not_called()
            self.assertEqual(self.active(adapter), 1)
            return {"outer": True}
        with patch.object(adapter, "_chat_unadmitted", side_effect=outer):
            self.assertEqual(adapter._chat("s", "u"), {"outer": True})
        self.assertEqual(self.active(adapter), 0)
