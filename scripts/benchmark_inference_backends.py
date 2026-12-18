#!/usr/bin/env python3
"""M3 weighted qualification benchmark for Jetson Orin Nano inference backends (llama.cpp vs TensorRT Edge-LLM).

Supports:
- `--mode live`: on-device Jetson Orin Nano qualification against real local endpoints (`llama-server`
  and/or TensorRT Edge-LLM), reading real sysfs/INA3221/PSI telemetry. Claims `OBSERVED` ONLY when
  physical Jetson hardware, INA3221 power, and live server metrics are actually observed.
- `--mode offline-rehearsal`: deterministic rehearsal against local mock servers (loopback HTTP when
  socket bind is permitted, else deterministic in-process mock transport). Explicitly labeled
  `SYNTHETIC_DETERMINISTIC` with `hardware_telemetry_claimed: false` — NEVER fabricates hardware telemetry.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.inference_backend import (
    ORIN_NANO_SPEC,
    InferenceRequest,
    LlamaCppBackend,
    OrinPrecisionUnsupportedError,
    ScheduledInferenceExecutor,
    TensorRTEdgeLLMBackend,
    validate_orin_precision,
)
from noema_orin.jetson_telemetry import collect_jetson_telemetry
from noema_orin.llm_client import build_choice_schema
from noema_orin.preflight import _MODELS, run_preflight
from noema_orin.replay_eval import (
    DEFAULT_HELDOUT_PCT,
    DEFAULT_ROLES,
    DEFAULT_SPLIT_SALT,
    POLICIES,
    cognition_metrics,
    evaluate_replay,
    hardware_summary,
    load_fleet,
    score_v1_additions,
    useful_outcomes_by_role,
)
from noema_orin.terminal_reservation import TerminalReservationStore

NOT_COMPUTABLE = "NOT_COMPUTABLE"
RESIDENTS = (
    ("m01", "founder"),
    ("m02", "quartermaster"),
    ("m03", "custodian"),
    ("m04", "archivist"),
    ("m05", "speaker"),
    ("m06", "surveyor"),
)

# M3 weighted qualification rubric (weights sum to 1.00).
M3_WEIGHTS: dict[str, float] = {
    "useful_outcomes": 0.25,
    "decision_quality": 0.15,
    "sustained_tok_s": 0.12,
    "ttft_ms": 0.10,
    "p95_latency_ms": 0.10,
    "memory_mib": 0.08,
    "ina3221_watts": 0.05,
    "thermals_c": 0.04,
    "energy_per_useful_outcome_j": 0.04,
    "multi_agent_fairness": 0.04,
    "recovery_behavior": 0.03,
}


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, float(value))), 4)


def score_m3_dimensions(metrics: dict[str, Any]) -> dict[str, Any]:
    """Compute normalized [0, 1] per-dimension scores and weighted M3 qualification score.

    Missing or `NOT_COMPUTABLE` hardware metrics are NEVER defaulted to 0 or 1; they stay
    `NOT_COMPUTABLE` and are excluded from `observed_weight_fraction` so offline rehearsals
    never impersonate physical hardware qualification.
    """
    scores: dict[str, Any] = {}

    def _num(key: str) -> float | None:
        val = metrics.get(key)
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) else None

    uo = _num("useful_outcomes_rate")
    scores["useful_outcomes"] = _clamp01(uo) if uo is not None else NOT_COMPUTABLE

    dq = _num("decision_quality")
    scores["decision_quality"] = _clamp01(dq) if dq is not None else NOT_COMPUTABLE

    tps = _num("sustained_tok_s")
    scores["sustained_tok_s"] = _clamp01(tps / 40.0) if tps is not None else NOT_COMPUTABLE

    ttft = _num("ttft_ms")
    scores["ttft_ms"] = _clamp01(1.0 - max(0.0, ttft - 50.0) / 950.0) if ttft is not None else NOT_COMPUTABLE

    p95 = _num("p95_latency_ms")
    scores["p95_latency_ms"] = _clamp01(1.0 - max(0.0, p95 - 150.0) / 2850.0) if p95 is not None else NOT_COMPUTABLE

    mem_avail = _num("memory_avail_mib")
    scores["memory_mib"] = _clamp01(mem_avail / 3072.0) if mem_avail is not None else NOT_COMPUTABLE

    watts = _num("ina3221_watts")
    scores["ina3221_watts"] = _clamp01(1.0 - max(0.0, watts - 7.0) / 18.0) if watts is not None else NOT_COMPUTABLE

    temp_c = _num("thermals_c")
    scores["thermals_c"] = _clamp01(1.0 - max(0.0, temp_c - 45.0) / 40.0) if temp_c is not None else NOT_COMPUTABLE

    ej = _num("energy_per_useful_outcome_j")
    scores["energy_per_useful_outcome_j"] = _clamp01(1.0 - max(0.0, ej - 10.0) / 240.0) if ej is not None else NOT_COMPUTABLE

    fair = _num("multi_agent_fairness")
    scores["multi_agent_fairness"] = _clamp01(fair) if fair is not None else NOT_COMPUTABLE

    rec = _num("recovery_behavior")
    scores["recovery_behavior"] = _clamp01(rec) if rec is not None else NOT_COMPUTABLE

    observed_weight = sum(M3_WEIGHTS[k] for k, v in scores.items() if isinstance(v, (int, float)))
    raw_weighted = sum(M3_WEIGHTS[k] * v for k, v in scores.items() if isinstance(v, (int, float)))
    full_ready = abs(observed_weight - 1.0) < 1e-9
    return {
        "weights": dict(M3_WEIGHTS),
        "dimension_scores": scores,
        "observed_weight_fraction": round(observed_weight, 4),
        "weighted_score_full": round(raw_weighted, 4) if full_ready else NOT_COMPUTABLE,
        "weighted_score_observed_subset": round(raw_weighted / observed_weight, 4) if observed_weight > 0 else NOT_COMPUTABLE,
    }


def _mock_response_body(payload: dict[str, Any], *, profile: str) -> dict[str, Any]:
    """Deterministic OpenAI-compatible response body for offline rehearsal."""
    # Parse expected choice from user JSON prompt deterministically.
    user_msg = ""
    for msg in payload.get("messages") or []:
        if isinstance(msg, dict) and msg.get("role") == "user":
            user_msg = str(msg.get("content") or "")
    choice_idx = 0
    try:
        parsed_user = json.loads(user_msg)
        choice_idx = int(parsed_user.get("expected_choice", 0))
    except Exception:
        choice_idx = 0
    # Identical neutral synthetic timings across all profiles so offline rehearsal never biases ranking.
    timings = {"prompt_ms": 100.0, "predicted_per_second": 25.0, "prompt_n": 180, "predicted_n": 18}
    return {
        "id": f"cmpl-synth-{profile}-{choice_idx}",
        "object": "chat.completion",
        "model": payload.get("model", "synthetic"),
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": json.dumps({"choice": choice_idx, "reason_code": "role_work"}),  # T-4 turn shape
            },
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 180, "completion_tokens": 18, "total_tokens": 198},
        "timings": timings,
    }


@contextmanager
def _local_mock_server(profile: str):
    """Spin up a local loopback HTTP mock server; fall back cleanly to in-process callable if bind is restricted."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.endswith("/health"):
                body = json.dumps({"status": "ok"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            body = json.dumps(_mock_response_body(payload, profile=profile)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    try:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    except OSError:
        # Sandboxed environment without socket bind permission: use deterministic in-process mock transport.
        def inproc_post(url: str, payload: dict[str, Any], timeout: float):
            t0 = time.monotonic()
            body = _mock_response_body(payload, profile=profile)
            elapsed_ms = max(0.5, (time.monotonic() - t0) * 1000.0 + 2.5)
            return 200, body, elapsed_ms

        yield "http://127.0.0.1:0/v1", inproc_post, "inprocess_mock"
        return

    server.daemon_threads = False
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    loopback_reachable = False
    try:
        import urllib.request

        with urllib.request.urlopen(base + "/health", timeout=1.0) as resp:
            loopback_reachable = int(getattr(resp, "status", 0)) == 200
    except Exception:
        loopback_reachable = False
    if not loopback_reachable:
        server.shutdown()
        server.server_close()
        thread.join(1.0)

        def inproc_post(url: str, payload: dict[str, Any], timeout: float):
            t0 = time.monotonic()
            body = _mock_response_body(payload, profile=profile)
            elapsed_ms = max(0.5, (time.monotonic() - t0) * 1000.0 + 2.5)
            return 200, body, elapsed_ms

        yield "http://127.0.0.1:0/v1", inproc_post, "inprocess_mock"
        return
    try:
        yield f"{base}/v1", None, "loopback_http"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(1.0)


def _precision_guardrail_check() -> dict[str, Any]:
    rejected: dict[str, bool] = {}
    for bad in ("FP8", "NVFP4", "FP4"):
        try:
            validate_orin_precision(bad)
            rejected[bad] = False
        except OrinPrecisionUnsupportedError:
            rejected[bad] = True
    accepted = [validate_orin_precision(p) for p in ("INT4_AWQ", "INT8", "FP16")]
    return {
        "orin_unsupported_rejected": rejected,
        "orin_supported_accepted": accepted,
        "all_guardrails_passed": all(rejected.values()) and accepted == ["INT4_AWQ", "INT8", "FP16"],
    }


def _run_backend_workload(
    backend,
    *,
    rounds_per_agent: int,
    scope: str,
    hw_telemetry: dict[str, Any] | None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="noema-m3-bench-") as tmp:
        store = TerminalReservationStore.initialize(Path(tmp) / "reservations.db", limit=1000)
        executor = ScheduledInferenceExecutor(backend, store)
        schema = build_choice_schema(4)
        requests: list[InferenceRequest] = []
        seq_counter = 0
        for r in range(rounds_per_agent):
            for idx, (member, role) in enumerate(RESIDENTS):
                seq_counter += 1
                expected_choice = (idx + r) % 4
                user_payload = json.dumps({
                    "member": member,
                    "role": role,
                    "round": r,
                    "expected_choice": expected_choice,
                    "options": [
                        {"i": 0, "action": "CONTRACT_FULFILL"},
                        {"i": 1, "action": "REPAIR"},
                        {"i": 2, "action": "RECONSTRUCT_PUBLISH"},
                        {"i": 3, "action": "AGREEMENT_FORM"},
                    ],
                }, sort_keys=True)
                requests.append(InferenceRequest(
                    scope=scope,
                    agent_id=member,
                    request_id=f"{backend.backend_name}-{member}-r{r}-{seq_counter}",
                    generation="gen-m3-1",
                    system=f"Role: {role}. Choose one valid option index as JSON.",
                    user=user_payload,
                    max_tokens=48,
                    temperature=0.0,
                    timeout=10.0,
                    response_format=schema,
                    priority=1 if role == "custodian" else 0,
                ))

        batch_results = executor.execute_batch_fair(requests)
        # Capture multi-agent fairness BEFORE the single-agent recovery probe so m03 recovery never skews Jain's index.
        fairness = executor.fairness_report()

        # Exercise recovery behavior: inject one CANCELLED_EXECUTION_ENDED and verify clean recovery next turn.
        cancel_req = InferenceRequest(
            scope=scope,
            agent_id="m03",
            request_id=f"{backend.backend_name}-cancel-probe",
            generation="gen-m3-1",
            system="Role: custodian.",
            user=json.dumps({"expected_choice": 1}),
            max_tokens=32,
            temperature=0.0,
            timeout=5.0,
            response_format=schema,
        )
        cancel_resp = executor.execute_one(cancel_req, cancel_during_exec=True)
        recover_req = InferenceRequest(
            scope=scope,
            agent_id="m03",
            request_id=f"{backend.backend_name}-recover-probe",
            generation="gen-m3-1",
            system="Role: custodian.",
            user=json.dumps({"expected_choice": 1}),
            max_tokens=32,
            temperature=0.0,
            timeout=5.0,
            response_format=schema,
        )
        recover_resp = executor.execute_one(recover_req)
        recovery_summary = store.summary()
        recovery_ok = (
            (not cancel_resp.ok)
            and cancel_resp.receipt_state == "CANCELLED_EXECUTION_ENDED"
            and recover_resp.ok
            and recover_resp.receipt_state == "COMPLETED"
            and recovery_summary["held"] == 0
        )

        completed = [resp for _req, resp in batch_results if resp.ok and resp.receipt_state == "COMPLETED"]
        correct_choices = 0
        for req, resp in batch_results:
            if resp.ok and isinstance(resp.content, dict):
                expected = json.loads(req.user).get("expected_choice")
                if resp.content.get("choice") == expected:
                    correct_choices += 1

        latencies = sorted(r.total_ms for r in completed)
        ttfts = [r.ttft_ms for r in completed if isinstance(r.ttft_ms, (int, float))]
        tps_vals = [r.tokens_per_second for r in completed if isinstance(r.tokens_per_second, (int, float))]

        # Hardware & timing performance metrics stay strictly NOT_COMPUTABLE during offline rehearsal
        # (when hw_telemetry is None) so mock timings can never rank one backend above another.
        if hw_telemetry is None:
            p95_ms: Any = NOT_COMPUTABLE
            mean_ttft_ms: Any = NOT_COMPUTABLE
            mean_tps: Any = NOT_COMPUTABLE
        else:
            p95_ms = latencies[min(len(latencies) - 1, max(0, math.ceil(0.95 * len(latencies)) - 1))] if latencies else NOT_COMPUTABLE
            mean_ttft_ms = round(sum(ttfts) / len(ttfts), 2) if ttfts else NOT_COMPUTABLE
            mean_tps = round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else NOT_COMPUTABLE
        total_req = len(batch_results)
        useful_rate = round(len(completed) / total_req, 4) if total_req else 0.0
        decision_quality = round(correct_choices / total_req, 4) if total_req else 0.0

        # Hardware telemetry (strictly NOT_COMPUTABLE in offline-rehearsal).
        mem_avail: Any = NOT_COMPUTABLE
        watts: Any = NOT_COMPUTABLE
        thermals: Any = NOT_COMPUTABLE
        energy_j: Any = NOT_COMPUTABLE
        if hw_telemetry is not None:
            if isinstance(hw_telemetry.get("mem_avail_mib"), (int, float)):
                mem_avail = float(hw_telemetry["mem_avail_mib"])
            if isinstance(hw_telemetry.get("vdd_in_mw"), (int, float)):
                watts = round(float(hw_telemetry["vdd_in_mw"]) / 1000.0, 3)
            temps = [
                float(hw_telemetry[k])
                for k in ("cpu_temp_c", "gpu_temp_c")
                if isinstance(hw_telemetry.get(k), (int, float))
            ]
            if temps:
                thermals = round(max(temps), 1)
            if isinstance(watts, float) and latencies and len(completed) > 0:
                total_s = sum(latencies) / 1000.0
                energy_j = round((watts * total_s) / len(completed), 3)

        raw_metrics = {
            "useful_outcomes_rate": useful_rate,
            "decision_quality": decision_quality,
            "sustained_tok_s": mean_tps,
            "ttft_ms": mean_ttft_ms,
            "p95_latency_ms": p95_ms,
            "memory_avail_mib": mem_avail,
            "ina3221_watts": watts,
            "thermals_c": thermals,
            "energy_per_useful_outcome_j": energy_j,
            "multi_agent_fairness": fairness["jains_fairness_index"],
            "recovery_behavior": 1.0 if recovery_ok else 0.0,
        }
        rubric = score_m3_dimensions(raw_metrics)
        return {
            "backend": backend.backend_name,
            "model": backend.model_name,
            "precision": backend.precision,
            "requests_total": total_req,
            "requests_completed_with_receipt": len(completed),
            "recovery_verified": recovery_ok,
            "recovery_reservation_summary": recovery_summary,
            "metrics": raw_metrics,
            "fairness": fairness,
            "rubric": rubric,
        }


def run_offline_rehearsal(*, rounds_per_agent: int = 2) -> dict[str, Any]:
    """Deterministic synthetic rehearsal exercising both backends, #337 receipts, and Orin precision guardrails."""
    guardrails = _precision_guardrail_check()
    results: dict[str, Any] = {}
    transports: dict[str, str] = {}

    with _local_mock_server("llama_cpp_cuda") as (url, http_post, transport):
        transports["llama_cpp_cuda"] = transport
        llama = LlamaCppBackend(
            base_url=url,
            model="qwen2.5-3b-instruct-q4_k_m",
            precision="INT4",
            http_post=http_post,
        )
        results["llama_cpp_cuda"] = _run_backend_workload(
            llama, rounds_per_agent=rounds_per_agent, scope="scope.m3.rehearsal", hw_telemetry=None
        )

    with _local_mock_server("tensorrt_edge_llm") as (url, http_post, transport):
        transports["tensorrt_edge_llm"] = transport
        trt = TensorRTEdgeLLMBackend(
            base_url=url,
            model="Qwen3-4B-Instruct-AWQ",
            precision="INT4_AWQ",
            http_post=http_post,
        )
        results["tensorrt_edge_llm"] = _run_backend_workload(
            trt, rounds_per_agent=rounds_per_agent, scope="scope.m3.rehearsal", hw_telemetry=None
        )

    return {
        "schema_version": 1,
        "mode": "offline-rehearsal",
        "evidence_scope": "SYNTHETIC_DETERMINISTIC",
        "claim_label": "SYNTHETIC_DETERMINISTIC",
        "hardware_telemetry_claimed": False,
        "hardware_dimensions_status": NOT_COMPUTABLE,
        "target_hardware_spec": ORIN_NANO_SPEC,
        "transports": transports,
        "precision_guardrails": guardrails,
        "backends": results,
    }


def run_live_qualification(
    *,
    llama_url: str,
    llama_model: str,
    trt_url: str | None,
    trt_model: str,
    trt_precision: str,
    rounds_per_agent: int = 2,
    telemetry_sampler=None,
) -> dict[str, Any]:
    """On-device qualification against live endpoints and real Jetson Orin Nano sysfs/INA3221/PSI telemetry."""
    pf = run_preflight()
    is_jetson = pf.get("device_family") == "JETSON_ORIN_NANO_CANDIDATE"
    sample_hw = telemetry_sampler or (lambda: collect_jetson_telemetry(include_psi=True))
    guardrails = _precision_guardrail_check()
    results: dict[str, Any] = {}
    hw_by_backend: dict[str, dict[str, Any]] = {}

    llama = LlamaCppBackend(base_url=llama_url, model=llama_model, precision="INT4")
    hw_llama = sample_hw()
    hw_by_backend["llama_cpp_cuda"] = hw_llama
    results["llama_cpp_cuda"] = _run_backend_workload(
        llama, rounds_per_agent=rounds_per_agent, scope="scope.m3.live", hw_telemetry=hw_llama
    )
    if trt_url:
        trt = TensorRTEdgeLLMBackend(base_url=trt_url, model=trt_model, precision=trt_precision)
        hw_trt = sample_hw()
        hw_by_backend["tensorrt_edge_llm"] = hw_trt
        results["tensorrt_edge_llm"] = _run_backend_workload(
            trt, rounds_per_agent=rounds_per_agent, scope="scope.m3.live", hw_telemetry=hw_trt
        )

    has_real_hw = (
        is_jetson
        and pf.get("l4t_release") != NOT_COMPUTABLE
        and bool(results)
        and all(
            isinstance(hw_by_backend[name].get("vdd_in_mw"), (int, float))
            and results[name]["requests_completed_with_receipt"] > 0
            for name in results
        )
    )
    return {
        "schema_version": 1,
        "mode": "live",
        "evidence_scope": "PHYSICAL_ORIN_LIVE_BENCHMARK",
        "claim_label": "OBSERVED" if has_real_hw else "NOT_COMPUTABLE",
        "hardware_telemetry_claimed": has_real_hw,
        "preflight": pf,
        "hardware_telemetry_by_backend": hw_by_backend,
        "target_hardware_spec": ORIN_NANO_SPEC,
        "precision_guardrails": guardrails,
        "backends": results,
    }


def _parse_pairs(text: str) -> dict[str, str]:
    pairs = {}
    for item in filter(None, (part.strip() for part in text.split(","))):
        key, sep, value = item.partition("=")
        if not sep or not key.strip() or not value.strip():
            raise SystemExit(f"bad pair {item!r}: expected key=value")
        pairs[key.strip()] = value.strip()
    return pairs


def run_offline_replay(args: argparse.Namespace) -> dict[str, Any]:
    """T-6: score a baseline policy on held-out D-078 sessions and summarise outcomes per role."""
    roles = _parse_pairs(args.roles) if args.roles else dict(DEFAULT_ROLES)
    fleet = load_fleet(args.minds_root, roles=roles, stream=True)
    replay = evaluate_replay(fleet, POLICIES[args.policy], policy_name=args.policy,
                             salt=args.split_salt, heldout_pct=args.heldout_pct,
                             cognition=cognition_metrics(args.minds_root, roles=roles))
    useful = useful_outcomes_by_role(args.minds_root, roles=roles)
    useful_total = sum(int(r["journal"].get("numerator") or 0) for r in useful.values())
    samples: list[dict[str, Any]] = []
    if args.hardware_samples is not None:
        loaded = json.loads(args.hardware_samples.read_text(encoding="utf-8"))
        samples = [s for s in loaded if isinstance(s, dict)] if isinstance(loaded, list) else []
    load = {k: (int(v) if v.isdigit() else v) for k, v in _parse_pairs(args.load).items()}
    stall_samples: list[dict[str, Any]] = []
    if getattr(args, "stall_samples", None) is not None:  # D-144: JSON lines from `stall_measures sample`
        for line in args.stall_samples.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                stall_samples.append(row)
    hardware = hardware_summary(samples, mem_total_mib=args.mem_total_mib, useful_outcomes=useful_total,
                                load=load if samples else None, stall_samples=stall_samples)
    peak = hardware["peak_ram"]
    rubric = score_v1_additions({
        "offline_replay_agreement": replay["metrics"]["agreement_with_accepted"]["value"],
        "json_schema_validity": replay["metrics"]["json_schema_validity"]["value"],
        "goal_proposal_validity": replay["metrics"]["goal_proposal_validity"]["value"],
        "min_available_mib": peak.get("min_available_mib") if peak["status"] == "OBSERVED" else None,
    })
    return {
        "schema_version": 1,
        "mode": "offline-replay",
        "evidence_scope": "OFFLINE_REPLAY_D078",
        "claim_label": "INFERRED",
        "replay": replay,
        "useful_outcomes": useful,
        "hardware": hardware,
        "v1_rubric": rubric,
    }


def run_goal_replay(args: argparse.Namespace, policy) -> dict[str, Any]:
    """T-9 (D-138): score a policy's GoalProposal validity on the captured goal boundaries of held-out sessions."""
    from noema_orin.goal_replay import evaluate_goal_replay, load_cases

    roles = _parse_pairs(args.roles) if args.roles else dict(DEFAULT_ROLES)
    return evaluate_goal_replay(load_cases(args.minds_root, roles=roles), policy, policy_name=args.goal_policy,
                                salt=args.split_salt, heldout_pct=args.heldout_pct, max_cases=args.max_cases)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("live", "offline-rehearsal", "offline-replay", "goal-replay"),
                        default="offline-rehearsal")
    parser.add_argument("--rounds", type=int, default=2, help="rounds per resident agent (m01-m06)")
    parser.add_argument("--llama-url", default="http://127.0.0.1:8081/v1")
    parser.add_argument("--llama-model", default="qwen2.5-3b-instruct-q4_k_m")
    parser.add_argument("--trt-url", default=None, help="TensorRT Edge-LLM endpoint URL for --mode live")
    parser.add_argument("--trt-model", default="Qwen3-4B-Instruct-AWQ")
    parser.add_argument("--trt-precision", default="INT4_AWQ")
    replay = parser.add_argument_group("offline-replay (T-6): D-078 transitions already on disk; no network")
    replay.add_argument("--minds-root", type=Path, default=Path.home() / "noema-players",
                        help="directory holding <member>/mind/ (transitions and outcome journal)")
    replay.add_argument("--roles", default=None, help="member=role pairs, comma-separated (default: m01-m06 roster)")
    replay.add_argument("--policy", choices=sorted(POLICIES), default="repeat-previous",
                        help="model-free baseline policy to score")
    replay.add_argument("--heldout-pct", type=int, default=DEFAULT_HELDOUT_PCT)
    replay.add_argument("--split-salt", default=DEFAULT_SPLIT_SALT)
    replay.add_argument("--hardware-samples", type=Path, default=None,
                        help="JSON list of {t, mem_available_mib, watts} sampled under the stated load")
    replay.add_argument("--stall-samples", type=Path, default=None,
                        help="JSON lines from `python -m noema_orin.stall_measures sample` (D-144)")
    replay.add_argument("--mem-total-mib", type=float, default=7620.0)
    replay.add_argument("--load", default="residents=6,kiosk=1", help="what ran while sampling, recorded as stated")
    goal = parser.add_argument_group(
        "goal-replay (T-9): goal boundaries captured under <member>/mind/; uses --minds-root, --roles and the split")
    goal.add_argument("--goal-policy", choices=("first-untargeted", "endpoint"), default="first-untargeted",
                      help="first-untargeted is a model-free floor; endpoint asks --goal-url")
    goal.add_argument("--goal-url", default=None,
                      help="the candidate's OpenAI route on a cand-* slot; the residents' :8081 is refused")
    goal.add_argument("--goal-model", default=None)
    goal.add_argument("--goal-timeout", type=float, default=15.0)
    goal.add_argument("--max-cases", type=int, default=None,
                      help="score at most this many held-out cases, shared equally by the members")
    args = parser.parse_args(argv)

    if args.mode == "goal-replay":
        from noema_orin.goal_replay import endpoint_policy, first_untargeted

        if args.goal_policy == "endpoint":
            if not args.goal_url or not args.goal_model:
                parser.error("--goal-policy endpoint needs --goal-url and --goal-model")
            try:
                policy = endpoint_policy(args.goal_url, args.goal_model, timeout=args.goal_timeout)
            except ValueError as exc:
                parser.error(str(exc))
        else:
            policy = first_untargeted
        print(json.dumps(run_goal_replay(args, policy), sort_keys=True, allow_nan=False))
        return 0

    if args.mode == "offline-replay":
        report = run_offline_replay(args)
        print(json.dumps(report, sort_keys=True, allow_nan=False))
        return 0

    if args.mode == "offline-rehearsal":
        report = run_offline_rehearsal(rounds_per_agent=max(1, args.rounds))
        print(json.dumps(report, sort_keys=True, allow_nan=False))
        ok = report["precision_guardrails"]["all_guardrails_passed"] and all(
            b["recovery_verified"] and b["requests_completed_with_receipt"] == b["requests_total"]
            for b in report["backends"].values()
        )
        return 0 if ok else 1

    report = run_live_qualification(
        llama_url=args.llama_url,
        llama_model=args.llama_model,
        trt_url=args.trt_url,
        trt_model=args.trt_model,
        trt_precision=args.trt_precision,
        rounds_per_agent=max(1, args.rounds),
    )
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0 if report["claim_label"] == "OBSERVED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
