"""Explicit source-only rollout safety composition. Not live admission authority."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import math
import os
from pathlib import Path
import time
from typing import Any

from .host_admission import HostAdmission, system_boot_domain
from .inference_deadline import run_request
from .scope import PersistenceScope

_PSI_DEGRADE_LEVELS = frozenset({"HIGH", "CRITICAL"})


def psi_pressure_route(
    sample: Mapping[str, Any] | None,
    *,
    requested_tier: str | None,
    num_predict: int,
) -> tuple[str | None, int, bool, str]:
    """Pressure-aware routing hook (#336): degrade to cheap/System-1 local tier on HIGH/CRITICAL PSI.

    Returns `(effective_tier, effective_num_predict, degraded, psi_level)`.
    Unknown or absent PSI fields never alter routing.
    """
    if not isinstance(sample, Mapping):
        return requested_tier, num_predict, False, "UNKNOWN"
    psi_status = sample.get("psi_status")
    psi_level = str(sample.get("psi_level") or "UNKNOWN").upper()
    if psi_status != "OBSERVED":
        return requested_tier, num_predict, False, "UNKNOWN"
    some = sample.get("psi_some_pct")
    full = sample.get("psi_full_pct")
    if some is not None or full is not None:
        if (
            type(some) not in (int, float)
            or type(full) not in (int, float)
            or not math.isfinite(some)
            or not math.isfinite(full)
            or not (0.0 <= some <= 100.0 and 0.0 <= full <= 100.0)
        ):
            return requested_tier, num_predict, False, "UNKNOWN"
    if psi_level not in ("NORMAL", "ELEVATED", "HIGH", "CRITICAL"):
        if type(some) in (int, float) and type(full) in (int, float):
            if full >= 10.0 or some >= 50.0:
                psi_level = "CRITICAL"
            elif full >= 2.0 or some >= 20.0:
                psi_level = "HIGH"
            elif full >= 0.5 or some >= 5.0:
                psi_level = "ELEVATED"
            else:
                psi_level = "NORMAL"
        else:
            return requested_tier, num_predict, False, "UNKNOWN"
    if psi_level == "CRITICAL":
        return "cheap", min(int(num_predict), 48), True, "CRITICAL"
    if psi_level == "HIGH":
        return "cheap", min(int(num_predict), 60), True, "HIGH"
    return requested_tier, num_predict, False, psi_level


@dataclass(frozen=True)
class RolloutRuntime:
    scope: PersistenceScope
    host_gate: HostAdmission
    timeout: float
    pressure_probe: object
    minimum_available_mib: int
    _ephemeral: dict[str, Any] = field(default_factory=dict, init=False, repr=False, compare=False)

    def pressure(self) -> float:
        """Read current hardware, never a cached/configured zero-load default."""
        self._ephemeral.clear()
        started = time.monotonic()
        try:
            sample = self.pressure_probe()
            gpu, memory = sample['gpu_load_pct'], sample['mem_avail_mib']
            if any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) for v in (gpu, memory)):
                raise ValueError
            if not 0 <= gpu <= 100 or memory < 0 or time.monotonic() - started > 2:
                raise ValueError
            base = 1.0 if memory <= self.minimum_available_mib else gpu / 100.0
            self._ephemeral['last_sample'] = dict(sample)
            if base < 1.0 and sample.get('psi_status') == 'OBSERVED':
                _tier, _np, _deg, psi_level = psi_pressure_route(sample, requested_tier=None, num_predict=80)
                if psi_level == 'CRITICAL':
                    return max(base, 0.9)
                if psi_level == 'HIGH':
                    return max(base, 0.75)
            return base
        except Exception:
            self._ephemeral.clear()
            raise RuntimeError('inference_unknown_pressure') from None

    def run(self, adapter, system, user, *, num_predict, tier, response_format):
        host = self.host_gate.acquire(stop=adapter.stop)
        if not host.granted:
            raise RuntimeError('inference_host_' + host.reason)
        try:
            adapter._check_phase2_stop()

            sample = self._ephemeral.get('last_sample')
            effective_tier, effective_predict, degraded, psi_level = psi_pressure_route(
                sample, requested_tier=tier, num_predict=num_predict
            )
            adapter._last_psi_level = psi_level
            adapter._last_pressure_degraded = degraded

            request = {
                'base_url': adapter.base_url, 'model': adapter.model,
                'timeout': adapter.timeout, 'system': system, 'user': user,
                'num_predict': effective_predict, 'tier': effective_tier,
                'response_format': response_format,
                'breaker': {'consecutive_failures': adapter.breaker.consecutive_failures,
                            'open_until_ts': adapter.breaker.open_until_ts},
                'cloud': getattr(adapter, 'stats_cloud', 0),
            }
            # Fresh interpreter copies no SDK sessions, stores or native threads.
            # The host flock duplicate intentionally survives Controller death.
            worker_lock = self.host_gate.duplicate_for_worker(host.lease)
            try:
                payload = run_request(request, timeout=self.timeout, stop=adapter.stop,
                                      host_lock_fd=worker_lock)
            finally:
                os.close(worker_lock)
            # Publish only known backend telemetry after a complete successful IPC.
            if (type(payload) is not dict or type(payload.get('answer')) is not dict
                    or type(payload.get('flags')) is not list or len(payload['flags']) != 3
                    or any(type(v) is not bool for v in payload['flags'])
                    or type(payload.get('cloud')) is not int or payload['cloud'] < 0
                    or type(payload.get('failures')) is not int or payload['failures'] < 0
                    or type(payload.get('open_until')) not in (int, float)
                    or not math.isfinite(payload['open_until'])):
                raise RuntimeError('inference_worker_failed')
            for key, value in zip(('_last_local_s1', '_last_local', '_last_remote'), payload['flags']):
                setattr(adapter, key, value)
            adapter.stats_cloud = payload['cloud']
            adapter.breaker.consecutive_failures = payload['failures']
            adapter.breaker.open_until_ts = payload['open_until']
            return payload['answer']
        finally:
            self._ephemeral.pop('last_sample', None)
            # The deadline helper has reaped its child before this is reached.
            self.host_gate.release(host.lease)


def prepare(client, adapter, *, expected_scope, root, mind, host_root, stop,
            timeout, pressure_probe, minimum_available_mib):
    """Verify one official read before opening any scoped cognition.

    Expected scope is only a comparison. This API neither installs nor starts a
    Controller, submits actions, enrolls, migrates charters or enables the CLI.
    """
    from .official_client import read_authenticated_observation
    from .scope import require_scope

    scope = require_scope(expected_scope)
    if getattr(adapter, 'phase2_enabled', False):
        raise ValueError('rollout runtime already configured')
    if (stop is None or not callable(getattr(stop, 'is_set', None))
            or not callable(pressure_probe)
            or isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or not 0 < timeout <= 55
            or type(minimum_available_mib) is not int or not 64 <= minimum_available_mib <= 32768
            or any(not Path(p).is_absolute() for p in (root, mind, host_root))):
        raise ValueError('invalid rollout safety policy')
    try:
        if stop.is_set():
            raise ValueError('rollout stopped')
        # Probe the platform before observation, but create no files or stores.
        system_boot_domain()
    except Exception:
        raise ValueError('rollout safety unavailable') from None
    runtime = RolloutRuntime(scope, HostAdmission(Path(host_root)), float(timeout),
                             pressure_probe, minimum_available_mib)
    context = read_authenticated_observation(client, scope)
    adapter.configure_phase2(root=root, mind=mind, controller_id=scope.controller_id,
                             profile=scope.profile, protocol=scope.protocol,
                             expected_player=scope.player_id)
    adapter.stop = stop
    adapter.rollout_runtime = runtime
    if not adapter._bind_phase2(context['canonical']):
        raise ValueError('rollout persistence unavailable')
    adapter.begin_phase2_session()
    return context
