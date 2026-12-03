"""M3 unit tests: TensorRT Edge-LLM & #337 receipts, #336 PSI integration, #194 consequence ablation, and benchmark rehearsal."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from noema_orin.consequence_eval import run_consequence_ablation
from noema_orin.host_admission import HostAdmission
from noema_orin.inference_backend import (
    InferenceRequest,
    LlamaCppBackend,
    OrinPrecisionUnsupportedError,
    ScheduledInferenceExecutor,
    TensorRTEdgeLLMBackend,
    jains_fairness_index,
    validate_orin_precision,
)
from noema_orin.jetson_telemetry import (
    PsiMonitor,
    classify_psi_level,
    collect_jetson_telemetry,
)
from noema_orin.pressure_probe_fixture import Snapshot, StallEvidence
from noema_orin.rollout_runtime import RolloutRuntime, psi_pressure_route
from noema_orin.scope import PersistenceScope
from noema_orin.terminal_reservation import TerminalReservationStore, WorkKey

ROOT = Path(__file__).resolve().parents[1]


def _psi_text(some_us: int, full_us: int) -> str:
    return (
        f"some avg10=0.00 avg60=0.00 avg300=0.00 total={some_us}\n"
        f"full avg10=0.00 avg60=0.00 avg300=0.00 total={full_us}\n"
    )


class _DictProbe:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = dict(files)

    def read_text(self, path: str) -> str:
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]


def _ok_http(choice: int = 0, *, tps: float = 34.0, ttft_ms: float = 70.0):
    seen_payloads: list[dict] = []

    def _call(url: str, payload: dict, timeout: float):
        seen_payloads.append(payload)
        return 200, {
            "choices": [{"message": {"content": json.dumps({"choice": choice, "why": "ok"})}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 14},
            "timings": {"prompt_ms": ttft_ms, "predicted_per_second": tps},
        }, 12.5

    return _call, seen_payloads


class InferenceBackendAndReceiptsTests(unittest.TestCase):
    def test_orin_precision_guardrail_rejects_fp8_nvfp4_fp4_and_accepts_supported(self):
        for unsupported in ("FP8", "fp8", "NVFP4", "nvfp4", "FP4", "MXFP4", "FP8_E4M3", "INT2", ""):
            with self.subTest(precision=unsupported):
                with self.assertRaises(OrinPrecisionUnsupportedError):
                    validate_orin_precision(unsupported)
                with self.assertRaises(OrinPrecisionUnsupportedError):
                    TensorRTEdgeLLMBackend(model="Qwen3-4B-Instruct-AWQ", precision=unsupported)

        for supported in ("INT4_AWQ", "int4-awq", "INT8", "FP16", "W4A16"):
            with self.subTest(precision=supported):
                backend = TensorRTEdgeLLMBackend(model="Qwen3-4B-Instruct-AWQ", precision=supported)
                self.assertEqual(backend.backend_name, "tensorrt_edge_llm")
                self.assertEqual(backend.target_spec["cuda_arch"], "sm_87")
                self.assertEqual(backend.target_spec["tensorrt_version"], "11.4")

        with self.assertRaises(ValueError):
            TensorRTEdgeLLMBackend(model="Qwen3-4B-Instruct-AWQ", precision="INT4_AWQ", cuda_arch="sm_90")

    def test_scheduled_executor_terminal_receipt_lifecycle_and_no_http200_without_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "reservations.db"
            store = TerminalReservationStore.initialize(db_path, limit=64)
            http_fn, seen = _ok_http(choice=2)
            backend = TensorRTEdgeLLMBackend(model="Qwen3-4B-Instruct-AWQ", precision="INT4_AWQ", http_post=http_fn)
            executor = ScheduledInferenceExecutor(backend, store)

            # 1. Normal RESERVED -> RUNNING -> COMPLETED.
            req1 = InferenceRequest(
                scope="scope.m3", agent_id="m01", request_id="req.1", generation="g1",
                system="sys m01", user="user m01",
            )
            r1 = executor.execute_one(req1)
            self.assertTrue(r1.ok)
            self.assertEqual(r1.receipt_state, "COMPLETED")
            self.assertEqual(r1.content, {"choice": 2, "why": "ok"})
            self.assertEqual(store.status(WorkKey("scope.m3", "tensorrt_edge_llm", "g1", "req.1")), "COMPLETED")

            # 2. Cancel before claim -> NEVER_STARTED tombstone.
            req2 = InferenceRequest(
                scope="scope.m3", agent_id="m02", request_id="req.2", generation="g1",
                system="sys m02", user="user m02",
            )
            r2 = executor.execute_one(req2, cancel_before_claim=True)
            self.assertFalse(r2.ok)
            self.assertEqual(r2.receipt_state, "NEVER_STARTED")
            self.assertEqual(store.status(WorkKey("scope.m3", "tensorrt_edge_llm", "g1", "req.2")), "NEVER_STARTED")

            # 3. Cancel during exec -> CANCELLED_EXECUTION_ENDED, releases hold cleanly.
            req3 = InferenceRequest(
                scope="scope.m3", agent_id="m03", request_id="req.3", generation="g1",
                system="sys m03", user="user m03",
            )
            r3 = executor.execute_one(req3, cancel_during_exec=True)
            self.assertFalse(r3.ok)
            self.assertEqual(r3.receipt_state, "CANCELLED_EXECUTION_ENDED")
            self.assertEqual(store.summary()["held"], 0)

            # 4. CRITICAL #337 rule: HTTP 200 without durable COMPLETED commit MUST NOT count as completed!
            def _unlink_then_200(url: str, payload: dict, timeout: float):
                db_path.unlink()
                return http_fn(url, payload, timeout)

            backend_fail_commit = TensorRTEdgeLLMBackend(
                model="Qwen3-4B-Instruct-AWQ", precision="INT4_AWQ", http_post=_unlink_then_200
            )
            exec_fail = ScheduledInferenceExecutor(backend_fail_commit, store)
            req4 = InferenceRequest(
                scope="scope.m3", agent_id="m04", request_id="req.4", generation="g1",
                system="sys m04", user="user m04",
            )
            r4 = exec_fail.execute_one(req4)
            self.assertFalse(r4.ok)
            self.assertIsNone(r4.content)
            self.assertEqual(r4.receipt_state, "UNKNOWN")
            self.assertEqual(r4.error, "terminal_receipt_commit_failed")
            self.assertEqual(exec_fail.fairness_report()["per_agent"]["m04"]["completed"], 0)
            self.assertEqual(exec_fail.fairness_report()["per_agent"]["m04"]["receipt_failures"], 1)
            self.assertFalse(db_path.exists())

    def test_fair_round_robin_and_strict_per_agent_context_isolation_across_six_residents(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TerminalReservationStore.initialize(Path(tmp) / "res.db", limit=64)
            http_fn, seen = _ok_http(choice=1)
            backend = LlamaCppBackend(model="qwen2.5-3b-instruct-q4_k_m", precision="INT4", http_post=http_fn)
            executor = ScheduledInferenceExecutor(backend, store)

            agents = ("m01", "m02", "m03", "m04", "m05", "m06")
            batch = [
                InferenceRequest(
                    scope="scope.m3",
                    agent_id=aid,
                    request_id=f"req-{aid}-{rnd}",
                    generation="g1",
                    system=f"private-sys-{aid}",
                    user=f"private-user-{aid}-turn-{rnd}",
                )
                for aid in agents
                for rnd in (1, 2)
            ]
            results = executor.execute_batch_fair(batch)
            self.assertEqual(len(results), 12)
            # Round-robin interleaving: first 6 executions visit all 6 distinct residents once.
            self.assertEqual([req.agent_id for req, _ in results[:6]], list(agents))
            self.assertEqual([req.agent_id for req, _ in results[6:]], list(agents))
            self.assertTrue(all(resp.ok and resp.receipt_state == "COMPLETED" for _, resp in results))
            # Strict per-agent isolation: every payload carries exactly 2 messages (its own system + user).
            for (req, _resp), payload in zip(results, seen):
                self.assertEqual(len(payload["messages"]), 2)
                self.assertIn(req.agent_id, payload["messages"][0]["content"])
                self.assertIn(req.agent_id, payload["messages"][1]["content"])
            fair = executor.fairness_report()
            self.assertEqual(fair["jains_fairness_index"], 1.0)
            self.assertEqual(jains_fairness_index([2, 2, 2, 2, 2, 2]), 1.0)


class PsiTelemetryAndRolloutRoutingTests(unittest.TestCase):
    def test_collect_jetson_telemetry_psi_observed_and_fail_closed_unknown(self):
        # 1. Non-PSI host (macOS / missing /proc/pressure/memory) fails closed to psi_status=UNKNOWN.
        mac_sample = collect_jetson_telemetry(probe=_DictProbe({}), include_psi=True)
        self.assertEqual(mac_sample["psi_status"], "UNKNOWN")
        self.assertEqual(mac_sample["psi_reason"], "psi_unavailable")
        self.assertEqual(mac_sample["psi_level"], "UNKNOWN")
        self.assertEqual(mac_sample["psi_some_pct"], "NOT_COMPUTABLE")
        self.assertEqual(mac_sample["psi_full_pct"], "NOT_COMPUTABLE")

        # 2. Same-boot valid PSI interval -> OBSERVED with accurate percentages & level classification.
        first = Snapshot("boot-orin-1", 10_000_000, _psi_text(100_000, 10_000))
        probe = _DictProbe({
            "/proc/sys/kernel/random/boot_id": "boot-orin-1\n",
            "/proc/pressure/memory": _psi_text(350_000, 40_000),  # +250ms some (25%), +30ms full (3%) over 1s -> HIGH
            "/proc/meminfo": "MemAvailable:    2048000 kB\n",
        })
        obs_sample = collect_jetson_telemetry(
            probe=probe,
            include_psi=True,
            psi_first=first,
            psi_boot="boot-orin-1",
            psi_now_us=11_000_000,
        )
        self.assertEqual(obs_sample["psi_status"], "OBSERVED")
        self.assertEqual(obs_sample["psi_level"], "HIGH")
        self.assertEqual(obs_sample["psi_some_pct"], 25.0)
        self.assertEqual(obs_sample["psi_full_pct"], 3.0)

        # 3. Anomalous / mismatched boot fails closed to UNKNOWN.
        bad_boot = collect_jetson_telemetry(
            probe=probe,
            include_psi=True,
            psi_first=first,
            psi_boot="boot-orin-2",
            psi_now_us=11_000_000,
        )
        self.assertEqual(bad_boot["psi_status"], "UNKNOWN")
        self.assertEqual(bad_boot["psi_level"], "UNKNOWN")

        # 4. PsiMonitor tracks consecutive same-boot intervals and fails closed on boot change.
        ticks = iter([1_000_000, 2_000_000, 3_000_000])
        mon = PsiMonitor(probe=probe, clock_us=lambda: next(ticks))
        ev1 = mon.sample()
        self.assertEqual((ev1.status, ev1.reason), ("UNKNOWN", "awaiting_interval_sample"))
        probe.files["/proc/pressure/memory"] = _psi_text(900_000, 190_000)  # +55% some, +15% full -> CRITICAL
        ev2 = mon.sample()
        self.assertEqual(ev2.status, "OBSERVED")
        self.assertEqual(classify_psi_level(ev2), "CRITICAL")
        probe.files["/proc/sys/kernel/random/boot_id"] = "boot-orin-rebooted\n"
        ev3 = mon.sample()
        self.assertEqual((ev3.status, ev3.reason), ("UNKNOWN", "boot_unverified"))

    def test_rollout_runtime_psi_pressure_degrades_tier_to_cheap(self):
        # Pure routing hook checks across PSI levels.
        self.assertEqual(
            psi_pressure_route({"psi_status": "OBSERVED", "psi_level": "NORMAL"}, requested_tier="strong", num_predict=120),
            ("strong", 120, False, "NORMAL"),
        )
        self.assertEqual(
            psi_pressure_route({"psi_status": "OBSERVED", "psi_level": "HIGH"}, requested_tier="strong", num_predict=120),
            ("cheap", 60, True, "HIGH"),
        )
        self.assertEqual(
            psi_pressure_route({"psi_status": "OBSERVED", "psi_level": "CRITICAL"}, requested_tier="strong", num_predict=120),
            ("cheap", 48, True, "CRITICAL"),
        )
        self.assertEqual(
            psi_pressure_route({"psi_status": "UNKNOWN", "psi_level": "UNKNOWN"}, requested_tier="strong", num_predict=120),
            ("strong", 120, False, "UNKNOWN"),
        )

        # RolloutRuntime.pressure() + run() degrade tier to 'cheap' under HIGH PSI without blocking.
        with tempfile.TemporaryDirectory() as tmp:
            host_root = Path(tmp).resolve() / "host"
            host_root.mkdir(mode=0o700)
            scope = PersistenceScope("hosted", "world.1", "gen.1", "v1", "ctrl.1", "player.1")
            runtime = RolloutRuntime(
                scope=scope,
                host_gate=HostAdmission(host_root),
                timeout=2.0,
                pressure_probe=lambda: {
                    "gpu_load_pct": 20.0,
                    "mem_avail_mib": 2048,
                    "psi_status": "OBSERVED",
                    "psi_level": "HIGH",
                    "psi_some_pct": 25.0,
                    "psi_full_pct": 3.0,
                },
                minimum_available_mib=1024,
            )
            p = runtime.pressure()
            self.assertEqual(p, 0.75)

            captured = {}

            def fake_run_request(req, *, timeout, stop, host_lock_fd):
                captured.update(req)
                return {"answer": {"choice": 0}, "flags": [True, False, False], "cloud": 0, "failures": 0, "open_until": 0.0}

            class _Adapter:
                base_url = "http://127.0.0.1:8081/v1"
                model = "m"
                timeout = 5.0
                stop = threading.Event()
                stats_cloud = 0

                class breaker:
                    consecutive_failures = 0
                    open_until_ts = 0.0

                def _check_phase2_stop(self):
                    pass

            ad = _Adapter()
            with patch("noema_orin.rollout_runtime.run_request", fake_run_request):
                out = runtime.run(ad, "sys", "usr", num_predict=120, tier="strong", response_format=None)
            self.assertEqual(out, {"choice": 0})
            self.assertEqual(captured["tier"], "cheap")
            self.assertEqual(captured["num_predict"], 60)
            self.assertTrue(ad._last_pressure_degraded)
            self.assertEqual(ad._last_psi_level, "HIGH")


class ConsequenceAblationAndBenchmarkTests(unittest.TestCase):
    def test_consequence_ablation_preserves_positive_neutral_and_negative_results_honestly(self):
        report = run_consequence_ablation(min_support=5)
        self.assertEqual(report["evidence_scope"], "SYNTHETIC_DETERMINISTIC_CONTROLLER_LOCAL")
        self.assertEqual(report["canonical_engine_authority"], "HOSTED_REDUCERS_ONLY")
        self.assertEqual(report["live_effectiveness"], "NOT_COMPUTABLE")
        self.assertEqual(report["summary"]["positive_scenarios"], 1)
        self.assertEqual(report["summary"]["neutral_scenarios"], 1)
        self.assertEqual(report["summary"]["negative_scenarios"], 1)
        by_name = {s["scenario"]: s for s in report["scenarios"]}
        self.assertGreater(by_name["positive_noisy_affordance_ranking"]["comparison"]["useful_rate_lift_vs_memory_and_goals"], 0.0)
        self.assertEqual(by_name["neutral_cold_start_abstention"]["comparison"]["useful_rate_lift_vs_memory_and_goals"], 0.0)
        self.assertLess(by_name["negative_regime_shift_stale_prior"]["comparison"]["useful_rate_lift_vs_memory_and_goals"], 0.0)
        for sc in report["scenarios"]:
            self.assertEqual(sc["comparison"]["label"], "INFERRED")
            for pol in ("stateless_baseline", "memory_and_goals", "memory_goals_consequence"):
                self.assertEqual(sc["policies"][pol]["observed"]["label"], "OBSERVED")
                self.assertEqual(sc["policies"][pol]["inferred"]["label"], "INFERRED")

    def test_evaluate_consequence_and_benchmark_scripts_offline_cli(self):
        env = {"PYTHONPATH": str(ROOT / "src")}
        p_ab = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "evaluate-consequence.py")],
            capture_output=True, text=True, env=env, timeout=15,
        )
        self.assertEqual(p_ab.returncode, 0, p_ab.stderr)
        ab_data = json.loads(p_ab.stdout)
        self.assertEqual(ab_data["summary"]["scenarios_total"], 3)

        p_bench = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "benchmark_inference_backends.py"), "--mode", "offline-rehearsal"],
            capture_output=True, text=True, env=env, timeout=20,
        )
        self.assertEqual(p_bench.returncode, 0, p_bench.stderr)
        bench_data = json.loads(p_bench.stdout)
        self.assertEqual(bench_data["claim_label"], "SYNTHETIC_DETERMINISTIC")
        self.assertFalse(bench_data["hardware_telemetry_claimed"])
        self.assertEqual(bench_data["hardware_dimensions_status"], "NOT_COMPUTABLE")
        self.assertTrue(bench_data["precision_guardrails"]["all_guardrails_passed"])
        for bname in ("llama_cpp_cuda", "tensorrt_edge_llm"):
            row = bench_data["backends"][bname]
            self.assertTrue(row["recovery_verified"])
            self.assertEqual(row["requests_completed_with_receipt"], row["requests_total"])
            self.assertEqual(row["metrics"]["ina3221_watts"], "NOT_COMPUTABLE")
            self.assertEqual(row["metrics"]["thermals_c"], "NOT_COMPUTABLE")
            self.assertEqual(row["rubric"]["weighted_score_full"], "NOT_COMPUTABLE")


if __name__ == "__main__":
    unittest.main()
