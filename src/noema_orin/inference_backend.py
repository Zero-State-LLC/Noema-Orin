"""Inference backend abstraction for Jetson Orin Nano (llama.cpp & NVIDIA TensorRT Edge-LLM) + #337 receipts.

Architecture invariants:
- `Noema-Orin` is strictly a non-privileged Controller host, never a canonical world engine.
- Shared model weights, strictly isolated per-agent context/memory across `m01`–`m06`.
- Target hardware: Jetson Orin Nano 8GB Developer Kit (JetPack 7.2 / L4T R39.2.2, CUDA `sm_87`,
  TensorRT 11.4). Explicitly rejects unsupported Orin precisions (`FP8`, `NVFP4`, `FP4`).
- Every scheduled inference call acquires a single-hold SQLite `#337` terminal receipt
  (`RESERVED -> RUNNING -> COMPLETED / CANCELLED_EXECUTION_ENDED / NEVER_STARTED`).
  An HTTP 200 without a durable `COMPLETED` commit is never counted as completed.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import math
import threading
import time
from typing import Any, Callable, Mapping, Protocol, Sequence
import urllib.request

from .llm_client import fetch_llama_metrics
from .nvtx_trace import nvtx_range
from .terminal_reservation import TerminalReservationStore, WorkKey

ORIN_NANO_SPEC: dict[str, Any] = {
    "device": "Jetson Orin Nano 8GB Developer Kit",
    "cuda_arch": "sm_87",
    "jetpack": "7.2",
    "l4t_release": "R39.2.2",
    "tensorrt": "11.4",
    "unified_memory_gib": 8,
}

ORIN_NANO_SUPPORTED_PRECISIONS = frozenset({"INT4_AWQ", "INT4", "W4A16", "INT8", "FP16"})
ORIN_NANO_UNSUPPORTED_PRECISIONS = frozenset({
    "FP8", "NVFP4", "FP4", "MXFP4", "MXFP8", "FP8_E4M3", "FP8_E5M2", "E4M3", "E5M2",
})
DEFAULT_TRT_EDGE_LLM_CANDIDATES = (
    "Qwen3-4B-Instruct-AWQ",
    "Llama-3.1-Nemotron-Nano-4B-v1.1-AWQ",
    "Nemotron-Mini-4B-Instruct-AWQ",
)


class OrinPrecisionUnsupportedError(ValueError):
    """Raised when a model precision unsupported on Jetson Orin Nano (`sm_87`) is requested."""


def validate_orin_precision(precision: str) -> str:
    """Validate and normalize quantization precision against the Jetson Orin Nano `sm_87` matrix."""
    if not isinstance(precision, str) or not precision.strip():
        raise OrinPrecisionUnsupportedError("precision must be a non-empty string")
    norm = precision.strip().upper().replace("-", "_").replace(" ", "_")
    if norm in ORIN_NANO_UNSUPPORTED_PRECISIONS or "FP8" in norm or "FP4" in norm:
        raise OrinPrecisionUnsupportedError(
            f"Precision '{precision}' is unsupported on Jetson Orin Nano (sm_87 / TensorRT 11.4); "
            f"supported precisions: {sorted(ORIN_NANO_SUPPORTED_PRECISIONS)}"
        )
    if norm not in ORIN_NANO_SUPPORTED_PRECISIONS:
        raise OrinPrecisionUnsupportedError(
            f"Precision '{precision}' is not in the Jetson Orin Nano allowlist "
            f"{sorted(ORIN_NANO_SUPPORTED_PRECISIONS)}"
        )
    return norm


@dataclass(frozen=True)
class InferenceRequest:
    """Isolated single-turn inference request for one resident mind."""

    scope: str
    agent_id: str
    request_id: str
    generation: str
    system: str
    user: str
    max_tokens: int = 80
    temperature: float = 0.3
    timeout: float = 15.0
    response_format: dict[str, Any] | None = None
    priority: int = 0


@dataclass(frozen=True)
class InferenceResponse:
    """Structured inference result paired with its durable `#337` receipt state."""

    ok: bool
    content: dict[str, Any] | None
    raw_text: str
    ttft_ms: float | None
    total_ms: float
    prompt_tokens: int
    completion_tokens: int
    tokens_per_second: float | None
    backend: str
    model: str
    precision: str
    receipt_state: str
    error: str | None = None


class InferenceBackend(Protocol):
    """Clean narrow protocol shared by local llama.cpp and TensorRT Edge-LLM adapters."""

    @property
    def backend_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    @property
    def precision(self) -> str: ...

    def complete(self, request: InferenceRequest) -> InferenceResponse: ...

    def health(self) -> dict[str, Any]: ...

    def metrics(self) -> dict[str, float]: ...


HttpCallable = Callable[[str, dict[str, Any], float], tuple[int, dict[str, Any], float]]


def _default_http_post(url: str, payload: dict[str, Any], timeout: float) -> tuple[int, dict[str, Any], float]:
    """Stdlib OpenAI-compatible HTTP POST returning `(status_code, json_body, elapsed_ms)`."""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
        method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = int(getattr(resp, "status", 200))
        body = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    return status, body if isinstance(body, dict) else {}, elapsed_ms


def _extract_json_content(raw_body: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str]:
    choices = raw_body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
        return None, ""
    msg = choices[0].get("message")
    text = str((msg if isinstance(msg, Mapping) else {}).get("content") or "").strip()
    if not text:
        return None, ""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        return None, text
    try:
        parsed = json.loads(text[start : end + 1])
    except ValueError:
        return None, text
    return (parsed if isinstance(parsed, dict) and parsed else None), text


def _extract_timings(raw_body: Mapping[str, Any], elapsed_ms: float) -> tuple[float | None, int, int, float | None]:
    usage = raw_body.get("usage") if isinstance(raw_body.get("usage"), Mapping) else {}
    timings = raw_body.get("timings") if isinstance(raw_body.get("timings"), Mapping) else {}
    prompt_tokens = int(usage.get("prompt_tokens") or timings.get("prompt_n") or 0)
    completion_tokens = int(usage.get("completion_tokens") or timings.get("predicted_n") or 0)
    ttft_raw = timings.get("prompt_ms") if timings.get("prompt_ms") is not None else timings.get("ttft_ms")
    ttft_ms = float(ttft_raw) if isinstance(ttft_raw, (int, float)) and math.isfinite(ttft_raw) else None
    tps_raw = timings.get("predicted_per_second") if timings.get("predicted_per_second") is not None else timings.get("tokens_per_second")
    if isinstance(tps_raw, (int, float)) and math.isfinite(tps_raw) and tps_raw > 0:
        tps = round(float(tps_raw), 2)
    elif completion_tokens > 0 and elapsed_ms > 0:
        tps = round(completion_tokens / (elapsed_ms / 1000.0), 2)
    else:
        tps = None
    return (round(ttft_ms, 2) if ttft_ms is not None else None), prompt_tokens, completion_tokens, tps


class LlamaCppBackend:
    """Adapter for existing CUDA `llama-server` OpenAI-compatible HTTP endpoint (`127.0.0.1:8081`)."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8081/v1",
        model: str = "qwen2.5-3b-instruct-q4_k_m",
        precision: str = "INT4",
        http_post: HttpCallable | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._precision = validate_orin_precision(precision)
        self._http_post = http_post or _default_http_post

    @property
    def backend_name(self) -> str:
        return "llama_cpp_cuda"

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def precision(self) -> str:
        return self._precision

    def _chat_endpoint(self) -> str:
        ep = self._base_url
        if not ep.endswith("/chat/completions"):
            ep = (ep if ep.endswith("/v1") else ep + "/v1") + "/chat/completions"
        return ep

    def complete(self, request: InferenceRequest) -> InferenceResponse:
        # Strict per-agent isolation: each call supplies only the caller's prompt, never shared history.
        payload: dict[str, Any] = {
            "model": self._model,
            "temperature": float(request.temperature),
            "max_tokens": max(16, int(request.max_tokens)),
            "cache_prompt": True,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
        }
        if request.response_format is not None:
            payload["response_format"] = request.response_format
        t0 = time.monotonic()
        try:
            with nvtx_range("llama_cpp_infer"):
                status, body, elapsed_ms = self._http_post(self._chat_endpoint(), payload, float(request.timeout))
        except Exception as exc:
            total_ms = round((time.monotonic() - t0) * 1000.0, 2)
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None, total_ms=total_ms,
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self.backend_name, model=self._model, precision=self._precision,
                receipt_state="UNKNOWN", error=type(exc).__name__,
            )
        try:
            content, raw_text = _extract_json_content(body if isinstance(body, Mapping) else {})
            ttft_ms, prompt_tok, comp_tok, tps = _extract_timings(body if isinstance(body, Mapping) else {}, elapsed_ms)
        except (ValueError, TypeError, KeyError):
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None, total_ms=round(elapsed_ms, 2),
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self.backend_name, model=self._model, precision=self._precision,
                receipt_state="UNCOMMITTED", error="malformed_response",
            )
        ok = status == 200 and content is not None
        return InferenceResponse(
            ok=ok,
            content=content,
            raw_text=raw_text,
            ttft_ms=ttft_ms,
            total_ms=round(elapsed_ms, 2),
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            tokens_per_second=tps,
            backend=self.backend_name,
            model=self._model,
            precision=self._precision,
            receipt_state="UNCOMMITTED",
            error=None if ok else f"http_{status}" if status != 200 else "invalid_json_content",
        )

    def health(self) -> dict[str, Any]:
        root = self._base_url.removesuffix("/v1")
        try:
            with urllib.request.urlopen(urllib.request.Request(root + "/health", method="GET"), timeout=2.0) as resp:
                ok = int(getattr(resp, "status", 200)) == 200
                return {"backend": self.backend_name, "ok": ok, "model": self._model, "precision": self._precision}
        except Exception:
            return {"backend": self.backend_name, "ok": False, "model": self._model, "precision": self._precision}

    def metrics(self) -> dict[str, float]:
        return fetch_llama_metrics(self._base_url)


class TensorRTEdgeLLMBackend:
    """NVIDIA TensorRT Edge-LLM backend adapter for Jetson Orin Nano 8GB (`sm_87`, JetPack 7.2 / L4T R39.2.2, TRT 11.4).

    Supports INT4 AWQ (`INT4_AWQ` / `W4A16`), `INT8`, and `FP16` engines (e.g., `Qwen3-4B-Instruct-AWQ`,
    `Nemotron` 4B candidates). Explicitly rejects `FP8`, `NVFP4`, and `FP4` via `OrinPrecisionUnsupportedError`.
    """

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8083/v1",  # 8081 chat llama-server, 8082 embed server (D-127)
        model: str = "Qwen3-4B-Instruct-AWQ",
        precision: str = "INT4_AWQ",
        engine_dir: str | None = None,
        cuda_arch: str = "sm_87",
        tensorrt_version: str = "11.4",
        jetpack_version: str = "7.2",
        l4t_release: str = "R39.2.2",
        max_batch_size: int = 1,
        max_seq_len: int = 4096,
        http_post: HttpCallable | None = None,
    ) -> None:
        self._precision = validate_orin_precision(precision)
        if cuda_arch != "sm_87":
            raise ValueError(f"TensorRTEdgeLLMBackend targets Jetson Orin Nano sm_87, got '{cuda_arch}'")
        if type(max_batch_size) is not int or not 1 <= max_batch_size <= 8:
            raise ValueError("max_batch_size must be in 1..8 for 8GB Orin Nano")
        if type(max_seq_len) is not int or not 256 <= max_seq_len <= 16384:
            raise ValueError("max_seq_len must be in 256..16384 for 8GB Orin Nano")
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._engine_dir = engine_dir
        self._cuda_arch = cuda_arch
        self._tensorrt_version = tensorrt_version
        self._jetpack_version = jetpack_version
        self._l4t_release = l4t_release
        self._max_batch_size = max_batch_size
        self._max_seq_len = max_seq_len
        self._http_post = http_post or _default_http_post

    @property
    def backend_name(self) -> str:
        return "tensorrt_edge_llm"

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def precision(self) -> str:
        return self._precision

    @property
    def target_spec(self) -> dict[str, Any]:
        return {
            "device": ORIN_NANO_SPEC["device"],
            "cuda_arch": self._cuda_arch,
            "tensorrt_version": self._tensorrt_version,
            "jetpack_version": self._jetpack_version,
            "l4t_release": self._l4t_release,
            "precision": self._precision,
            "model": self._model,
            "engine_dir": self._engine_dir,
            "max_batch_size": self._max_batch_size,
            "max_seq_len": self._max_seq_len,
        }

    def _chat_endpoint(self) -> str:
        ep = self._base_url
        if not ep.endswith("/chat/completions"):
            ep = (ep if ep.endswith("/v1") else ep + "/v1") + "/chat/completions"
        return ep

    def complete(self, request: InferenceRequest) -> InferenceResponse:
        # Shared engine weights, strictly isolated stateless per-agent context on every request.
        payload: dict[str, Any] = {
            "model": self._model,
            "temperature": float(request.temperature),
            "max_tokens": max(16, int(request.max_tokens)),
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "extra_body": {
                "precision": self._precision,
                "cuda_arch": self._cuda_arch,
                "stateless_context": True,
            },
        }
        if request.response_format is not None:
            payload["response_format"] = request.response_format
        t0 = time.monotonic()
        try:
            with nvtx_range("trt_edge_llm_infer"):
                status, body, elapsed_ms = self._http_post(self._chat_endpoint(), payload, float(request.timeout))
        except Exception as exc:
            total_ms = round((time.monotonic() - t0) * 1000.0, 2)
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None, total_ms=total_ms,
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self.backend_name, model=self._model, precision=self._precision,
                receipt_state="UNKNOWN", error=type(exc).__name__,
            )
        try:
            content, raw_text = _extract_json_content(body if isinstance(body, Mapping) else {})
            ttft_ms, prompt_tok, comp_tok, tps = _extract_timings(body if isinstance(body, Mapping) else {}, elapsed_ms)
        except (ValueError, TypeError, KeyError):
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None, total_ms=round(elapsed_ms, 2),
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self.backend_name, model=self._model, precision=self._precision,
                receipt_state="UNCOMMITTED", error="malformed_response",
            )
        ok = status == 200 and content is not None
        return InferenceResponse(
            ok=ok,
            content=content,
            raw_text=raw_text,
            ttft_ms=ttft_ms,
            total_ms=round(elapsed_ms, 2),
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            tokens_per_second=tps,
            backend=self.backend_name,
            model=self._model,
            precision=self._precision,
            receipt_state="UNCOMMITTED",
            error=None if ok else f"http_{status}" if status != 200 else "invalid_json_content",
        )

    def health(self) -> dict[str, Any]:
        root = self._base_url.removesuffix("/v1")
        try:
            with urllib.request.urlopen(urllib.request.Request(root + "/health", method="GET"), timeout=2.0) as resp:
                ok = int(getattr(resp, "status", 200)) == 200
                return {"backend": self.backend_name, "ok": ok, **self.target_spec}
        except Exception:
            return {"backend": self.backend_name, "ok": False, **self.target_spec}

    def metrics(self) -> dict[str, float]:
        root = self._base_url.removesuffix("/v1")
        try:
            with urllib.request.urlopen(urllib.request.Request(root + "/metrics", method="GET"), timeout=2.0) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
                return {str(k): float(v) for k, v in raw.items() if isinstance(v, (int, float))} if isinstance(raw, dict) else {}
        except Exception:
            return {}


@dataclass
class _AgentStats:
    submitted: int = 0
    completed: int = 0
    cancelled: int = 0
    denied: int = 0
    receipt_failures: int = 0
    unverified_held: int = 0
    total_wait_ms: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)


class ScheduledInferenceExecutor:
    """Fair single-hold scheduled executor integrating `#337` durable terminal receipts.

    Guarantees:
    - Shared model weights, strictly isolated per-agent context (no cross-agent history).
    - Every execution passes through `RESERVED -> RUNNING -> COMPLETED / CANCELLED_EXECUTION_ENDED`
      (or `NEVER_STARTED` if cancelled prior to backend claim) in `TerminalReservationStore`.
    - Never counts an HTTP 200 response unless `record_terminal(key, 'COMPLETED')` commits `True`.
    - Round-robin + bounded priority dispatch across independent resident minds (`m01`–`m06`).
    """

    def __init__(self, backend: InferenceBackend, store: TerminalReservationStore) -> None:
        self._backend = backend
        self._store = store
        self._lock = threading.Lock()
        self._stats: dict[str, _AgentStats] = {}
        self._rr_cursor: int = 0

    @property
    def backend(self) -> InferenceBackend:
        return self._backend

    @property
    def store(self) -> TerminalReservationStore:
        return self._store

    def _work_key(self, request: InferenceRequest) -> WorkKey:
        return WorkKey(
            scope=request.scope,
            backend=self._backend.backend_name,
            generation=request.generation,
            request_id=request.request_id,
        )

    def execute_one(
        self,
        request: InferenceRequest,
        *,
        cancel_before_claim: bool = False,
        cancel_during_exec: bool = False,
    ) -> InferenceResponse:
        """Execute one request with durable `#337` single-hold reservation and terminal receipt."""
        key = self._work_key(request)
        t_submit = time.monotonic()
        with self._lock:
            st = self._stats.setdefault(request.agent_id, _AgentStats())
            st.submitted += 1

        if not self._store.reserve(key):
            with self._lock:
                self._stats[request.agent_id].denied += 1
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None, total_ms=0.0,
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self._backend.backend_name, model=self._backend.model_name,
                precision=self._backend.precision, receipt_state="DENIED_RESERVATION",
                error="reservation_denied",
            )

        if cancel_before_claim:
            recorded = self._store.record_terminal(key, "NEVER_STARTED")
            state = "NEVER_STARTED" if recorded else self._store.status(key)
            with self._lock:
                self._stats[request.agent_id].cancelled += 1
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None,
                total_ms=round((time.monotonic() - t_submit) * 1000.0, 2),
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self._backend.backend_name, model=self._backend.model_name,
                precision=self._backend.precision, receipt_state=state,
                error="cancelled_before_claim",
            )

        if not self._store.claim(key):
            with self._lock:
                self._stats[request.agent_id].denied += 1
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None,
                total_ms=round((time.monotonic() - t_submit) * 1000.0, 2),
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self._backend.backend_name, model=self._backend.model_name,
                precision=self._backend.precision, receipt_state=self._store.status(key),
                error="claim_failed",
            )

        wait_ms = (time.monotonic() - t_submit) * 1000.0
        if cancel_during_exec:
            recorded = self._store.record_terminal(key, "CANCELLED_EXECUTION_ENDED")
            state = "CANCELLED_EXECUTION_ENDED" if recorded else "UNKNOWN"
            with self._lock:
                st = self._stats[request.agent_id]
                st.cancelled += 1
                st.total_wait_ms += wait_ms
            return InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None,
                total_ms=round((time.monotonic() - t_submit) * 1000.0, 2),
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self._backend.backend_name, model=self._backend.model_name,
                precision=self._backend.precision, receipt_state=state,
                error="cancelled_execution_ended",
            )

        try:
            raw_resp = self._backend.complete(request)
        except Exception as exc:
            raw_resp = InferenceResponse(
                ok=False, content=None, raw_text="", ttft_ms=None,
                total_ms=round((time.monotonic() - t_submit) * 1000.0, 2),
                prompt_tokens=0, completion_tokens=0, tokens_per_second=None,
                backend=self._backend.backend_name, model=self._backend.model_name,
                precision=self._backend.precision, receipt_state="UNKNOWN",
                error=type(exc).__name__,
            )
        if raw_resp.ok:
            # #337 invariant: NEVER count HTTP 200 without a durable COMPLETED terminal receipt!
            committed = self._store.record_terminal(key, "COMPLETED")
            if not committed:
                with self._lock:
                    st = self._stats[request.agent_id]
                    st.receipt_failures += 1
                    st.total_wait_ms += wait_ms
                return InferenceResponse(
                    ok=False, content=None, raw_text="", ttft_ms=raw_resp.ttft_ms,
                    total_ms=raw_resp.total_ms, prompt_tokens=raw_resp.prompt_tokens,
                    completion_tokens=0, tokens_per_second=None,
                    backend=raw_resp.backend, model=raw_resp.model, precision=raw_resp.precision,
                    receipt_state="UNKNOWN", error="terminal_receipt_commit_failed",
                )
            with self._lock:
                st = self._stats[request.agent_id]
                st.completed += 1
                st.total_wait_ms += wait_ms
                st.latencies_ms.append(raw_resp.total_ms)
            return InferenceResponse(
                ok=True,
                content=raw_resp.content,
                raw_text=raw_resp.raw_text,
                ttft_ms=raw_resp.ttft_ms,
                total_ms=raw_resp.total_ms,
                prompt_tokens=raw_resp.prompt_tokens,
                completion_tokens=raw_resp.completion_tokens,
                tokens_per_second=raw_resp.tokens_per_second,
                backend=raw_resp.backend,
                model=raw_resp.model,
                precision=raw_resp.precision,
                receipt_state="COMPLETED",
                error=None,
            )

        # #337 invariant: a client-side HTTP timeout, transport drop, or backend exception
        # (receipt_state == "UNKNOWN") does NOT prove server-side GPU execution ended. Keep the
        # single-hold reservation HELD in RUNNING rather than releasing it speculatively.
        if raw_resp.receipt_state == "UNKNOWN":
            with self._lock:
                st = self._stats[request.agent_id]
                st.unverified_held += 1
                st.total_wait_ms += wait_ms
            return InferenceResponse(
                ok=False, content=None, raw_text=raw_resp.raw_text, ttft_ms=raw_resp.ttft_ms,
                total_ms=raw_resp.total_ms, prompt_tokens=raw_resp.prompt_tokens,
                completion_tokens=0, tokens_per_second=None,
                backend=raw_resp.backend, model=raw_resp.model, precision=raw_resp.precision,
                receipt_state="UNKNOWN_HELD", error=raw_resp.error or "unverified_execution_drain",
            )

        # Explicit HTTP response received from server (execution definitively ended with error/invalid JSON):
        # record CANCELLED_EXECUTION_ENDED so single-hold releases safely.
        recorded = self._store.record_terminal(key, "CANCELLED_EXECUTION_ENDED")
        state = "CANCELLED_EXECUTION_ENDED" if recorded else "UNKNOWN"
        with self._lock:
            st = self._stats[request.agent_id]
            st.cancelled += 1
            st.total_wait_ms += wait_ms
        return InferenceResponse(
            ok=False, content=None, raw_text=raw_resp.raw_text, ttft_ms=raw_resp.ttft_ms,
            total_ms=raw_resp.total_ms, prompt_tokens=raw_resp.prompt_tokens,
            completion_tokens=raw_resp.completion_tokens, tokens_per_second=None,
            backend=raw_resp.backend, model=raw_resp.model, precision=raw_resp.precision,
            receipt_state=state, error=raw_resp.error or "execution_failed",
        )

    def execute_batch_fair(self, requests: Sequence[InferenceRequest]) -> list[tuple[InferenceRequest, InferenceResponse]]:
        """Dispatch a multi-agent batch using strict per-agent round-robin (with bounded priority tie-break)."""
        queues: dict[str, deque[InferenceRequest]] = {}
        order: list[str] = []
        for req in requests:
            if req.agent_id not in queues:
                queues[req.agent_id] = deque()
                order.append(req.agent_id)
            queues[req.agent_id].append(req)
        # Within each agent's own queue, higher priority runs first (preserving FIFO on equal priority).
        for aid in order:
            queues[aid] = deque(sorted(queues[aid], key=lambda r: -max(0, min(3, int(r.priority)))))

        results: list[tuple[InferenceRequest, InferenceResponse]] = []
        active = list(order)
        if active:
            shift = self._rr_cursor % len(active)
            active = active[shift:] + active[:shift]
        while active:
            next_round: list[str] = []
            for aid in active:
                req = queues[aid].popleft()
                resp = self.execute_one(req)
                results.append((req, resp))
                if queues[aid]:
                    next_round.append(aid)
            active = next_round
            self._rr_cursor += 1
        return results

    def fairness_report(self) -> dict[str, Any]:
        """Compute per-agent counts and Jain's fairness index across active resident minds."""
        with self._lock:
            per_agent = {
                aid: {
                    "submitted": st.submitted,
                    "completed": st.completed,
                    "cancelled": st.cancelled,
                    "denied": st.denied,
                    "receipt_failures": st.receipt_failures,
                    "unverified_held": st.unverified_held,
                    "mean_wait_ms": round(
                        st.total_wait_ms / max(1, st.completed + st.cancelled + st.receipt_failures + st.unverified_held),
                        2,
                    ),
                    "p95_latency_ms": _p95(st.latencies_ms),
                }
                for aid, st in sorted(self._stats.items())
            }
        counts = [row["completed"] for row in per_agent.values()]
        jain = jains_fairness_index(counts)
        return {
            "agents": len(per_agent),
            "jains_fairness_index": jain,
            "per_agent": per_agent,
            "reservation_summary": self._store.summary(),
        }


def jains_fairness_index(values: Sequence[float | int]) -> float | None:
    """Jain's fairness index in (0, 1]; returns None when empty or all zero."""
    nums = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0]
    if not nums:
        return None
    denom = len(nums) * sum(x * x for x in nums)
    if denom <= 0:
        return None
    return round((sum(nums) ** 2) / denom, 4)


def _p95(samples: Sequence[float]) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return round(float(ordered[idx]), 2)
