"""Orin decision adapter: local Ollama with bounded latency, scripted fallback (D-009).

Wraps noema-client adapters. On model timeout or unusable output, falls back to the
client's FirstValidAffordanceAdapter so a member never stalls a cycle. Every proposal
still passes the client's own validate_proposal and the role policy.
"""

import copy
import json
import math
import os
import time
import urllib.request
from contextlib import contextmanager, nullcontext
from typing import NamedTuple

from .engine_rules import (
    HARVEST_REFINED_AT,
    HARVEST_WORN_BELOW,
    MEMORY_REF_VERBS,
    MOVE_BASE_COST,
    STORAGE_CAPACITY,
    cargo_aboard,
)


@contextmanager
def inference_class_scope(adapter, cls: str):
    """Set `adapter._inference_class` for the block and restore it after (T-2, v1 SPEC R3)."""
    previous = getattr(adapter, "_inference_class", None)
    adapter._inference_class = cls
    try:
        yield
    finally:
        adapter._inference_class = previous


class OrinAdapter:
    def __init__(self, *, base_url: str, model: str, brief: str, timeout: float = 120.0, num_ctx: int = 4096) -> None:
        from noema_client.adapters.openai_compatible import SYSTEM_PROMPT
        from noema_client.adapters.scripted import FirstValidAffordanceAdapter

        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.system = SYSTEM_PROMPT + " Role: " + brief
        self.fallback = FirstValidAffordanceAdapter()
        self.stats = {"model": 0, "planner": 0, "fallback": 0, "loop_break": 0}
        self.s4_hold_turns = s4_hold_turns(os.environ)  # T-1: fails closed at startup on a bad value
        self.cycle_wait = cycle_wait_config(os.environ)  # CW-1 (#423): fails closed at startup on a bad value
        self.stats_cycle_wait: dict[str, int] = {}
        self.recent: list[dict] = []
        self.allowed: frozenset = frozenset()
        self.default_args: dict[str, dict] = {}
        self.verbs: set[str] = set()
        self.supply: set[str] = set()
        from .health import RoleHealthTracker, WorkersAICircuitBreaker

        self.breaker = WorkersAICircuitBreaker()
        self.health = RoleHealthTracker(role="")
        self._last_remote = False
        self.builds: tuple = ()
        self.focus_tracks: tuple[str, ...] = ()
        self.held_tracks: list[str] = []
        self.cohort_ids: set[str] = set()
        self.explorer = False
        self.memory = None
        self.world_map = None
        self.independent_mode = False
        self.memories: list[dict] = []
        self.stats_mem = 0
        self.dwell = 0
        self.on_turn = None
        self.self_id = None
        self.role_handles: dict[str, str] = {}
        self.policy_knobs: dict[str, float | int] = {}
        self.persona_traits: dict[str, float] = {}
        self.inference_scheduler = None  # T-2 (#395): set by players.py only with NOEMA_INFERENCE_SCHEDULER=1
        self.speech_drafter = None  # T-8 (#401): set by players.py only with NOEMA_GROUNDED_SPEECH=1
        self.goal_planner = None  # T-7 (#400): set by players.py; it asks a model only with NOEMA_GOAL_PLANNER=1 (D-138)
        self._inference_class: str | None = None
        self.mind_dir = None
        self.restricted_exits: dict[tuple[str, str], int] = {}  # D-104: (room, direction) -> last cycle it stays closed
        self._last_move: tuple[str, str] | None = None
        self.turn_log: list[dict] = []
        self.deep_time_seen: dict[str, int] = {"scars": 0, "lore": 0, "culture": 0, "inherited": 0}
        self._attested_targets: set[str] = set()
        self._last_social_turn: int = -999
        self.last_cycle: int | None = None
        self.last_playbook_state: str | None = None
        self.agenda_manager = None
        self.transition_log = None
        self.consequence_model = None
        self.consequence_scorer = None
        self.outcome_journal = None
        self.evidence_store = None
        self._welcome_proposal = None
        self.phase2_enabled = False
        self.rollout_runtime = None
        self.phase2_state = "disabled"
        self.persistence_scope = None
        self.stop = None
        self.resource_pressure = None
        self.inference_admission = None
        self.shared_projects = None
        self._inference_request_id = None
        import threading
        self._inference_lock = threading.Lock()

    def configure_phase2(self, *, root, mind, controller_id: str, profile: str,
                         protocol: str, expected_player: str | None = None) -> None:
        """Explicit source API, never an authorization or authenticated identity source."""
        from pathlib import Path

        self.phase2_enabled = True
        self.rollout_runtime = None
        self._phase2_root, self._phase2_base_mind = Path(root), Path(mind)
        self.charter_config_dir = Path(mind)
        self._phase2_inputs = {"controller_id": controller_id, "profile": profile, "protocol": protocol}
        self._phase2_player = expected_player
        self._phase2_sequences = {}
        self._phase2_session_scope = None
        self.phase2_state = "missing_scope_evidence"
        self._detach_phase2()

    def begin_phase2_session(self) -> None:
        """Pin an already-bound report owner before a new client session."""
        self._phase2_session_scope = self.persistence_scope

    def _detach_phase2(self) -> None:
        for key in ("memory", "world_map"):
            store = getattr(self, key, None)
            if store is not None:
                store.close()
            setattr(self, key, None)
        self.agenda_manager = None
        self.outcome_journal = None
        self.evidence_store = None
        self.transition_log = None
        self.consequence_model = None
        self.consequence_scorer = None
        self.inference_admission = None
        self.shared_projects = None
        self.persistence_scope = None
        self.active_charter = None
        self.memories = []
        self.recent = []
        self.turn_log = []
        self.held_tracks = []
        self.held_track = None
        self.build_room = None
        self.restricted_exits = {}
        self._vault_seen = {}
        self.role_handles = {}
        self.cohort_ids = set()
        self._last_move = None
        self.mind_dir = None

    def _validated_phase2_scope(self, observation):
        from .scope import PersistenceScope

        scope = self.persistence_scope
        inputs = getattr(self, "_phase2_inputs", None)
        if scope is None or not isinstance(inputs, dict):
            raise ValueError("bound phase2 scope and source inputs required")
        return PersistenceScope.from_canonical(observation, **inputs, expected=scope)

    def _bind_phase2(self, canonical: dict) -> bool:
        """Open only the fresh authenticated observation's namespace, never legacy data."""
        if not getattr(self, "phase2_enabled", False):
            return True
        from .scope import PersistenceScope

        try:
            runtime = getattr(self, "rollout_runtime", None)
            scope = PersistenceScope.from_canonical(
                canonical, **self._phase2_inputs,
                expected=runtime.scope if runtime is not None else None)
            sequence = canonical.get("sequence")
            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
                raise ValueError("missing observation sequence")
            if self._phase2_player is not None and scope.player_id != self._phase2_player:
                raise ValueError("Player identity changed")
            previous = self._phase2_sequences.get(scope, -1)
            if sequence < previous:
                raise ValueError("stale observation sequence")
            self._phase2_sequences[scope] = sequence
            if len(self._phase2_sequences) > 8:
                del self._phase2_sequences[next(iter(self._phase2_sequences))]
        except (ValueError, TypeError):
            self._detach_phase2()
            self.phase2_state = "missing_scope_evidence"
            return False
        if self.persistence_scope == scope:
            return True
        self._detach_phase2()
        try:
            from .agenda import AgendaManager
            from .consequence import attach_shadow
            from .memory import Memory, WorldMap
            from .memory_evidence import EvidenceStore
            from .outcome_memory import OutcomeJournal, observation_identity_conflicts
            from .rsi import load_agenda
            from .transitions import TransitionLog

            mind = scope.private_path(self._phase2_root)
            journal = OutcomeJournal(mind)
            namespace = {"controller_id": scope.controller_id, "profile": scope.profile,
                         "protocol": scope.protocol, "protocol_version": scope.protocol}
            recorded = [row.get("before", {}) for row in journal.rows + journal.abandoned]
            if not journal.available or any(
                observation_identity_conflicts(before, canonical)
                or any(key in before and before[key] != expected for key, expected in namespace.items())
                for before in recorded
            ):
                self.phase2_state = "persistence_unavailable"
                return False
            self.memory = Memory.scoped(self._phase2_root, scope=scope)
            self.evidence_store = EvidenceStore(self.memory)
            self.world_map = WorldMap.scoped(self._phase2_root, scope=scope)
            from .admission import SQLiteAdmission
            shared_key = scope.shared_path(self._phase2_root).parent.name
            boot_policy = {}
            if getattr(self, "rollout_runtime", None) is not None:
                from .host_admission import system_boot_domain
                boot_policy = {"require_boot_domain": True, "boot_domain_provider": system_boot_domain}
            self.inference_admission = SQLiteAdmission(self.world_map.db, scope=shared_key,
                                                       capacities={"inference": 1}, lease_seconds=90,
                                                       **boot_policy)
            from .civic_projects import SharedProjects
            self.shared_projects = SharedProjects(self.world_map.db, scope=shared_key)
            self._inference_request_id = None
            self.resource_pressure = None
            self.mind_dir = mind
            self.agenda_manager = AgendaManager.from_disk(mind)
            self.agenda_manager.bind(canonical)
            saved = load_agenda(mind)
            self.held_tracks = list(saved.get("held_tracks") or [])[-2:]
            self.held_track = self.held_tracks[-1] if self.held_tracks else None
            self.build_room = saved.get("build_room")
            self.outcome_journal = journal
            if journal.begin_session() is None:
                raise OSError("outcome journal session checkpoint unavailable")
            self.agenda_manager.attach_dependency_receipts(self.outcome_journal.dependency_receipts)
            self.transition_log = TransitionLog.from_env(mind, scope=scope)
            if self.transition_log is not None:
                self.transition_log.new_session()
            attach_shadow(self, mind)
            self.persistence_scope = scope
            self._phase2_player = scope.player_id
            self.phase2_state = "scope_verified"
            return True
        except Exception:
            self._detach_phase2()
            self.phase2_state = "persistence_unavailable"
            return False

    def reconcile_phase2(self, report) -> dict:
        """Consume one original owner's cumulative report, without action replay.

        Full observed identity and original-target benefit are independently
        checked before sharing a contribution. Config and public readiness are
        never substitutes for missing receipt observation identity.
        """
        from .scope import PersistenceScope
        scope = self.persistence_scope
        if (not self.phase2_enabled or scope is None or self.outcome_journal is None
                or scope != self._phase2_session_scope or self.shared_projects is None):
            return {"label": "TELEMETRY", "project_contributions": 0, "status": "UNBOUND"}
        contributions = 0
        role = str(self.health.role or "").rsplit("-", 1)[-1]

        def consume(row, after):
            nonlocal contributions
            if row.get("action") != "REPAIR":
                return
            before = row["before"]
            try:
                for observation in (before, after):
                    PersistenceScope.from_canonical(observation, **self._phase2_inputs, expected=scope)
            except (ValueError, TypeError):
                return
            target = row.get("target_id")

            def condition(observation):
                location = observation.get("location")
                entities = location.get("entities") if isinstance(location, dict) else None
                if not isinstance(entities, list):
                    return None
                matches = [e.get("condition") for e in entities if isinstance(e, dict)
                           and e.get("entity_id") == target]
                return matches[0] if len(matches) == 1 and type(matches[0]) is int else None

            original, current = condition(before), condition(after)
            if original is None or current is None:
                return
            project = next((p for p in self.shared_projects.current_rows()
                            if p["target_id"] == target), None)
            if project is None:
                return
            evidence = {"label": "OBSERVED", "status": "accepted", "settled": True,
                        "scope": self.shared_projects.scope, "receipt_id": row["id"],
                        "target_id": target, "action": "REPAIR",
                        "before_sequence": before.get("sequence"), "after_sequence": after.get("sequence"),
                        "before_condition": original, "after_condition": current}
            contributions += int(self.shared_projects.record_outcome(project["project_id"], role, evidence))

        def validate_observation(observation):
            self._validated_phase2_scope(observation)
            return True

        def record_settlement(row, after):
            from .typed_memory_writers import record_settled_outcome_evidence

            return record_settled_outcome_evidence(
                self.memory, row, after,
                validator=self._validated_phase2_scope,
                evidence_store=self.evidence_store,
            )

        validated_turns = set()
        counts = self.outcome_journal.reconcile(
            report, self.memory, self.agenda_manager, on_evidence=consume,
            observation_validator=validate_observation,
            on_terminal=lambda index, result: validated_turns.add(index),
            on_settlement=record_settlement)
        self.agenda_manager.save(self.mind_dir, held_tracks=self.held_tracks,
                                 build_room=getattr(self, "build_room", None))
        if self.transition_log is not None and validated_turns:
            # Filter original report ordinals, never compress the report or infer
            # validation from aggregate counters. Overflow and ambiguity abstain.
            self.transition_log.record_outcomes(report, validated_turns=frozenset(validated_turns))
        return {**counts, "project_contributions": contributions}

    def _shadow_consequence(self, canonical: dict, proposal):
        """C3 (#198): shadow-mode estimate for the chosen action. Read-only: it never alters the proposal,
        and a failure here must never stall a turn. None when shadow mode is off."""
        model = getattr(self, "consequence_model", None)
        if model is None:
            return None
        try:
            from .consequence import compact

            prediction = model.predict(canonical, proposal)
            scorer = getattr(self, "consequence_scorer", None)
            if scorer is not None:
                scorer.note(canonical, proposal, prediction)
            return compact(prediction)
        except Exception as exc:
            print(json.dumps({"consequence_error": type(exc).__name__}), flush=True)
            return None

    def _effective_social_cooldown(self) -> int:
        knobs = getattr(self, "policy_knobs", None) or {}
        traits = getattr(self, "persona_traits", None) or {}
        base = int(knobs.get("social_outreach_cooldown", 12))
        soc = max(0.0, min(1.0, float(traits.get("sociability", 0.5))))
        return max(4, min(36, int(round(base * (1.2 - 0.4 * soc)))))

    def _social_outreach_ready(self, current_turn: int | None = None) -> bool:
        turn_n = sum((getattr(self, "stats", None) or {}).values()) if current_turn is None else int(current_turn)
        last = int(getattr(self, "_last_social_turn", -999))
        return (turn_n - last) >= self._effective_social_cooldown()

    def _effective_energy_floor(self) -> int:
        knobs = getattr(self, "policy_knobs", None) or {}
        traits = getattr(self, "persona_traits", None) or {}
        base = int(knobs.get("energy_reserve_floor", 3))
        caution = float(traits.get("caution", 0.5))
        return max(1, min(6, base + (1 if caution >= 0.75 else 0)))

    def inference_class_scope(self, cls: str):
        """Name the R3 class of the model calls made inside this block (T-2)."""
        return inference_class_scope(self, cls)

    def _ground_speech(self, proposal, canonical: dict):
        """T-8 (R7): let the drafter redraft the text this proposal already carries. Returns (proposal, template)."""
        drafter = getattr(self, "speech_drafter", None)
        if drafter is None or proposal is None:
            return proposal, None
        welcome = proposal is getattr(self, "_welcome_proposal", None)
        try:
            drafted, template = drafter.speak(self, proposal, canonical)
        except Exception:
            return proposal, None  # a drafting fault never changes what the playbook sends
        if welcome:
            self._welcome_proposal = drafted  # the journal still records the greeting
        return drafted, template

    def _stop_for_outcome_capacity(self) -> None:
        self.outcome_capacity_declined = True
        self._welcome_proposal = None
        self._last_tier = None
        self._last_remote = self._last_local = self._last_local_s1 = False
        self.last_playbook_state = "OUTCOME_JOURNAL_CAPACITY"
        print(json.dumps({"stop": "outcome_journal_capacity"}), flush=True)

    # -- CW-1 (#423, spec #422): at most one forced WAIT per world cycle --------------------------------------
    def _cw_now(self) -> float:
        return getattr(self, "_cw_clock", time.monotonic)()

    def _cycle_wait_observe(self, canonical: dict) -> None:
        """Confirm last turn's WAIT from this observation, and start the count when the cycle changes.

        A WAIT sent at cycle c is confirmed when this observation shows a later cycle, or cycle c with a
        `last_consequence` that begins "You wait". Only WAIT writes `wait_until_cycle` (engine `acfac76`),
        so one confirmed WAIT covers the cycle, whatever the resident does next.
        """
        sent, self._cw_sent = getattr(self, "_cw_sent", None), None
        cycle = canonical.get("cycle")
        if type(cycle) is not int:
            return
        if sent is not None:
            sent_cycle, forced = sent
            consequence = str(canonical.get("last_consequence") or "")
            ok = cycle > sent_cycle or (cycle == sent_cycle and consequence.startswith("You wait"))
            if ok:
                self._cw_confirmed = sent_cycle
            if forced:
                key = "confirmed" if ok else "unconfirmed"
                self.stats_cycle_wait[key] = self.stats_cycle_wait.get(key, 0) + 1
        if cycle != getattr(self, "_cw_cycle", None):
            self._cw_cycle, self._cw_first_seen, self._cw_turns, self._cw_forced = cycle, self._cw_now(), 0, 0

    def _cycle_wait_apply(self, canonical: dict, proposal, source: str):
        """Return (proposal, replaced verb or None). Replaces the proposal with WAIT when the rule is due."""
        cycle = canonical.get("cycle")
        if type(cycle) is not int or cycle != getattr(self, "_cw_cycle", None):
            return proposal, None
        config = getattr(self, "cycle_wait", None)
        if config is None or not config.enabled or source == "reenter" or proposal is None:
            return proposal, None
        action = str(getattr(proposal, "action", "") or "").upper()
        if (action == "WAIT" or getattr(self, "_cw_confirmed", None) == cycle
                or self._cw_forced >= CYCLE_WAIT_MAX_FORCED
                or self._cw_turns < config.after_turns
                or self._cw_now() - self._cw_first_seen < config.min_seconds
                or (self.allowed and "WAIT" not in self.allowed)
                or any(isinstance(o, dict) and str(o.get("action") or o.get("verb") or "").upper() == "WAIT"
                       and o.get("available") is False for o in canonical.get("affordances") or [])):
            return proposal, None
        from noema_client.types import ActionProposal

        return ActionProposal(action="WAIT"), action

    def _cycle_wait_sent(self, canonical: dict, proposal, source: str) -> None:
        """Record an admitted turn and remember WAIT for observed confirmation."""
        cycle = canonical.get("cycle")
        if type(cycle) is not int or cycle != getattr(self, "_cw_cycle", None):
            return
        self._cw_turns += 1
        if source == "cycle_wait":
            self._cw_forced += 1
            self.stats_cycle_wait["forced"] = self.stats_cycle_wait.get("forced", 0) + 1
        if str(getattr(proposal, "action", "") or "").upper() == "WAIT":
            self._cw_sent = (cycle, source == "cycle_wait")

    def _turn_class(self, canonical: dict) -> str:
        """`survival` while the energy reserve floor is active, else `turn` (v1 SPEC R3)."""
        energy = (canonical.get("resources") or {}).get("energy")
        if type(energy) in (int, float) and math.isfinite(energy) and energy <= self._effective_energy_floor():
            return "survival"
        return "turn"

    def _effective_dwell_limit(self) -> int:
        knobs = getattr(self, "policy_knobs", None) or {}
        traits = getattr(self, "persona_traits", None) or {}
        base = int(knobs.get("dwell_before_route", 2))
        curiosity = float(traits.get("curiosity", 0.5))
        return max(1, min(4, base - (1 if curiosity >= 0.75 else 0)))

    def _effective_treasury_floor(self) -> int:
        traits = getattr(self, "persona_traits", None) or {}
        thrift = max(0.0, min(1.0, float(traits.get("thrift", 0.5))))
        return TREASURY_BUILD_FLOOR + int(round(max(0.0, thrift - 0.5) * 8))

    def _inspected_this_cycle(self, canonical: dict) -> set[str]:
        """#426: targets whose INSPECT was sent in this world cycle. Re-inspecting an unchanged entity in the same
        cycle adds no evidence (engine `acfac76`: `creditInspect` only sets `inspects[subject]`)."""
        held = getattr(self, "_cycle_inspects", None)
        cycle = canonical.get("cycle")
        return set(held[1]) if held and cycle is not None and held[0] == cycle else set()

    def _note_inspected(self, canonical: dict, proposal) -> None:
        """Record the final proposal's INSPECT target for this cycle (a replaced INSPECT is not recorded)."""
        cycle = canonical.get("cycle")
        target = getattr(proposal, "target_id", None)
        if cycle is None or getattr(proposal, "action", None) != "INSPECT" or not target:
            return
        held = getattr(self, "_cycle_inspects", None)
        if not held or held[0] != cycle:
            held = self._cycle_inspects = (cycle, set())
        held[1].add(str(target))

    def _inspect_novelty_window(self) -> int:
        knobs = getattr(self, "policy_knobs", None) or {}
        traits = getattr(self, "persona_traits", None) or {}
        w = max(0.0, min(1.0, float(knobs.get("inspect_novelty_weight", 0.6))))
        curiosity = max(0.0, min(1.0, float(traits.get("curiosity", 0.5))))
        return max(6, min(30, int(round(8 + (w * 0.7 + curiosity * 0.3) * 18))))

    def set_brief(self, brief: str) -> None:
        from noema_client.adapters.openai_compatible import SYSTEM_PROMPT

        self.system = SYSTEM_PROMPT + " Role: " + brief

    def _check_phase2_stop(self) -> None:
        if not getattr(self, "phase2_enabled", False):
            return
        from .admission import SQLiteAdmission
        stop = getattr(self, "stop", None)
        if stop is None or SQLiteAdmission._stopped(stop):
            raise RuntimeError("inference_stopped")

    def _chat(self, system: str, user: str, num_predict: int = 400,
              tier: str | None = None, *, response_format: dict | None = None) -> dict:
        """Admit the complete backend chain once. A denial never falls through."""
        if not getattr(self, "phase2_enabled", False):
            return self._chat_unadmitted(system, user, num_predict=num_predict,
                                         tier=tier, response_format=response_format)
        import uuid
        self._check_phase2_stop()
        gate = getattr(self, "inference_admission", None)
        scope = getattr(self, "persistence_scope", None)
        if gate is None or scope is None or not self._inference_lock.acquire(blocking=False):
            raise RuntimeError("inference_unavailable")
        result = None
        try:
            runtime = getattr(self, "rollout_runtime", None)
            if runtime is not None:
                self.resource_pressure = None
                self.resource_pressure = runtime.pressure()
            if self._inference_request_id is None:
                self._inference_request_id = uuid.uuid4().hex
            result = gate.acquire("inference", scope.controller_id, self._inference_request_id,
                                  pressure=self.resource_pressure, stop=self.stop, wait_seconds=0)
            if not result.granted:
                raise RuntimeError("inference_" + result.reason)
            self._check_phase2_stop()
            if runtime is not None:
                return runtime.run(self, system, user, num_predict=num_predict,
                                   tier=tier, response_format=response_format)
            return self._chat_unadmitted(system, user, num_predict=num_predict,
                                         tier=tier, response_format=response_format)
        finally:
            if result is not None and result.granted:
                gate.release(result.lease)
                self._inference_request_id = None
            self._inference_lock.release()

    def _chat_unadmitted(
        self,
        system: str,
        user: str,
        num_predict: int = 400,
        tier: str | None = None,
        *,
        response_format: dict | None = None,
    ) -> dict:
        """System-1 local Orin GPU (`NOEMA_INFERENCE_MODE=local_first`) or Workers AI primary (`cloud_first`).

        In `local_first` mode (T10/#164), routine choices run locally on `llama-server` with constrained
        JSON-schema decoding (`$0` marginal cost); Workers AI acts as System-2 escalation/failover.
        """
        import time

        from .llm_client import call_llama_server

        mode = os.environ.get("NOEMA_INFERENCE_MODE", "cloud_first").strip().lower()
        now = time.time()
        self._last_local_s1 = False
        self._last_local = False

        sched = getattr(self, "inference_scheduler", None)
        if sched is not None:
            # T-2 (D-129): one host-wide queue over the llama-server slot. A deadline miss raises
            # SchedulerAbstain to the caller; it never falls through to the cloud or the last resort.
            plain_call = call_llama_server
            cls = getattr(self, "_inference_class", None) or "turn"

            def call_llama_server(**kw):
                # T-13 (D-141): with receipts on, the scheduler runs `kw` in its supervised worker instead.
                return sched.run(cls, lambda timeout, max_tokens: plain_call(
                    **{**kw, "timeout": min(kw["timeout"], timeout), "max_tokens": max_tokens}),
                    max_tokens=kw["max_tokens"], llama_request=kw)

        self._check_phase2_stop()
        if mode == "local_first":
            local_url = os.environ.get("NOEMA_LOCAL_LLM_BASE", self.base_url)
            local_model = os.environ.get("NOEMA_LOCAL_LLM_MODEL", self.model)
            local_out = call_llama_server(
                base_url=local_url,
                model=local_model,
                system=system,
                user=user,
                response_format=response_format,
                max_tokens=max(num_predict, 60),
                timeout=min(self.timeout, 15.0),
            )
            if local_out is not None:
                self._last_remote = False
                self._last_local_s1 = True
                return local_out

        self._check_phase2_stop()
        cloud = None
        if not getattr(self, "independent_mode", False) and self.breaker.allow_remote(now):
            cloud = _cloud_call("/chat", system, user, max_tokens=max(num_predict, 80), timeout=20, tier=tier)
            if cloud is not None:
                self.breaker.record_success()
            elif os.environ.get("MEMORY_SYNC_URL") and self.breaker.record_failure(now):
                print(json.dumps({"workers_ai": "circuit_open", "cooldown_s": self.breaker.cooldown_seconds}), flush=True)
        self._last_remote = cloud is not None
        if cloud is not None:
            self.stats_cloud = getattr(self, "stats_cloud", 0) + 1
            return cloud
        self._check_phase2_stop()
        if os.environ.get("NOEMA_DECIDE_LOCAL_FALLBACK", "1") != "1":
            return {}
        # D-090: the last resort is llama-server's OpenAI route, with or without a JSON schema. The Ollama
        # /api/chat path is gone (llama-server answers it 404, and Ollama is retired on the Orin).
        llama_fb = call_llama_server(
            base_url=self.base_url,
            model=self.model,
            system=system,
            user=user,
            response_format=response_format,
            max_tokens=max(num_predict, 60),
            timeout=min(self.timeout, 20.0),
        )
        if llama_fb is not None:
            self._last_local = True  # D-075: a real local-model call (counted as a local fallback)
            return llama_fb
        return {}

    def _menu(self, context) -> list[dict]:
        from .planner import focus, refine

        canonical = context.get("canonical") or {}
        from .planner import prefer_builds

        options = _options(canonical, self.allowed)
        if self.role_handles:
            from .offices import refine_offices, retarget_create
            from .planner import home_org

            home = home_org(canonical)
            # Retarget before refine: refine drops a create whose name exists, and the engine only offers Notice.
            options = [m for m in (retarget_create(o, canonical, home) if o["action"] == "ORG_OFFICE_CREATE" else o
                                   for o in options) if m is not None]
        menu = refine(options, canonical, self.cohort_ids,
                      independent_mode=getattr(self, "independent_mode", False))
        if self.role_handles:
            menu = refine_offices(menu, canonical, home, self.role_handles, self.role_handles.get("founder"))
        if self.builds:
            menu = prefer_builds(menu, self.builds, self._built_classes())
        if self.supply and _hold_ready(canonical):
            # Hold has enough materials for a build or repair: stop gathering, spend them.
            menu = [{**o, "i": i} for i, o in enumerate(o for o in menu if o["action"] not in self.supply)]
        # D-051: SUPPLY is planner-only (need-gated, D-048); _ask hides it from the model.
        changed_subjects = _changed_published_subjects(canonical, getattr(self, "memory", None), menu)
        menu = _one_record_per_subject(menu, self._published_subjects(), changed_subjects=changed_subjects)
        menu = [{**o, "i": i} for i, o in enumerate(
            o for o in menu if o["action"] not in ("FOCUS", "COMMIT.FOCUS")
            or not self._pending(canonical, _proposal(o, self.default_args, self.memory)))]
        held_tracks = getattr(self, "held_tracks", None)
        desired_tracks = getattr(self, "focus_tracks", None) or None
        # Planner-only offers remain visible to the planner, but cannot justify
        # hiding navigation from a model/fallback that is forbidden to use them.
        # Drop already-held focus tracks before deciding whether local work exists.
        selectable_verbs = self.verbs - self._hidden_verbs()
        menu = focus(
            menu,
            selectable_verbs,
            getattr(self, "held_track", None),
            held_tracks=held_tracks,
            desired_tracks=desired_tracks,
        )
        if any(o["action"] in selectable_verbs and o["action"] not in ("CONSTRUCT", "BUILD") for o in menu):
            # S4: keep affordable, selectable role work ahead of wandering.
            menu = [{**o, "i": i} for i, o in enumerate(o for o in menu if o["action"] != "MOVE")]
        return menu

    def _pending(self, canonical: dict, proposal, metadata: dict | None = None) -> bool:
        journal = getattr(self, "outcome_journal", None)
        check = getattr(journal, "is_pending", None)
        return bool(check(canonical, proposal, metadata)) if callable(check) else False

    def _welcome(self, canonical: dict, options: list[dict]):
        """S11: the founder greets each non-cohort Player it meets, once, naming the Compact. Planner-only."""
        from noema_client.types import ActionProposal

        from .planner import home_org

        org = home_org(canonical)
        if not org or self.memory is None:
            return None
        greeted = {t for (t,) in self.memory.db.execute("SELECT text FROM facts WHERE kind='welcomed'").fetchall()}
        for o in options:
            pid = str(o.get("target_id") or "")
            if o["action"] != "MESSAGE" or not pid or pid in greeted or pid in (self.cohort_ids or set()):
                continue
            if pid.startswith("player.reach-maint"):
                continue  # operator tier, not a recruit
            name = next((x.get("name") for x in canonical.get("organizations") or []
                         if isinstance(x, dict) and x.get("org_id") == org), None) or "the Reach Compact"
            proposal = ActionProposal(action="MESSAGE", target_id=pid, arguments={
                "recipient_id": pid,
                "text": f"Welcome to Perihelion Reach. {name} keeps the Reach standing, supplied and remembered; "
                        "ask any of us for a hand."})
            if self._pending(canonical, proposal, {"welcome": True}):
                continue
            self._welcome_proposal = proposal  # private provenance, not a completed greeting
            return proposal
        return None

    def _fuel_for_build(self, canonical: dict, options: list[dict]):
        """D-063: a treasury build costs the holder 8 energy, and an empty hold rests only to 2. Carry cargo as
        WAIT fuel (+2 each): harvest into the pack, walk to the build room, then D-062 waits and D-061 builds."""
        from noema_client.types import ActionProposal

        from .planner import route

        loc = canonical.get("location") or {}
        here = loc.get("room_id")
        built = self._built_classes()
        if self.builds and all(b in built for b in self.builds):
            # D-094: every role class is built, so no treasury build will be offered: drop the fuel run.
            self.build_room = None
            return None
        if _treasury_build_waiting(canonical, self.builds, built) or any(
                (o.get("raw") or {}).get("acting_for") and o["action"] in ("CONSTRUCT", "BUILD") for o in options):
            self.build_room = here
        goal = getattr(self, "build_room", None)
        if not goal or _vault_storage(canonical) < TREASURY_BUILD_FLOOR or self.world_map is None:
            return None
        res = canonical.get("resources") or {}
        aboard = cargo_aboard(res["storage"]) if isinstance(res.get("storage"), (int, float)) else 0
        if aboard >= BUILD_FUEL_CARGO:
            if here == goal or not _can_afford_move(canonical):
                return None if here == goal else ActionProposal(action="WAIT")
            hop = self.world_map.next_hop(here, goal)
            exits = {e.get("to_room_id"): e.get("direction") for e in loc.get("exits") or [] if isinstance(e, dict)}
            return ActionProposal(action="MOVE", target_id=exits[hop]) if hop in exits else None
        pack = next((o for o in options if o["action"] == "HARVEST" and not (o.get("raw") or {}).get("acting_for")), None)
        if pack is not None:
            return _proposal(pack, self.default_args, self.memory)  # _harvest_amount sizes it (up to 8)
        if _offered_here(canonical, {"HARVEST"}):
            return ActionProposal(action="WAIT")  # D-064: harvestable here, short of energy 2: rest, don't walk off
        if not _can_afford_move(canonical):
            return None
        direction = route(canonical, self.world_map, {"HARVEST"}, explorer=False)
        return ActionProposal(action="MOVE", target_id=direction) if direction else None

    def _published_subjects(self) -> set[str]:
        if getattr(self, "memory", None) is None:
            return set()
        rows = self.memory.db.execute("SELECT text FROM facts WHERE kind='published' AND stale=0").fetchall()
        return {t for (t,) in rows}

    def _built_classes(self) -> set[str]:
        if self.memory is None:
            return set()
        rows = self.memory.db.execute("SELECT text FROM facts WHERE kind='built' AND stale=0").fetchall()
        return {t for (t,) in rows}

    def _ask(self, context, options):
        canonical = context.get("canonical") or {}
        recent = [f"{r['action']} {r.get('target') or ''}".strip() for r in self.recent[-5:]]
        # D-051: SUPPLY is planner-only (need-gated, D-048). The model spent 20/30 turns supplying blind.
        # S11: the founder's MESSAGE is planner-only too (one welcome per non-cohort Player).
        # D-059: notices are planner-only (posted when a new fact exists).
        # D-085: the model picks an index, never words, so a social option it picks always goes out textless
        # and the engine refuses it. Social verbs with text come only from the planner (notice, digest).
        hidden = set(self._hidden_verbs()) | TEXT_VERBS
        options = [{**o, "i": i} for i, o in enumerate(o for o in options if o["action"] not in hidden)]
        if not options:
            return None
        menu = [{k: o[k] for k in ("i", "action", "label")} for o in options[:24]]
        loc = canonical.get("location") or {}
        peer_ids = [str(p.get("player_id") or "") for p in canonical.get("players_here") or [] if isinstance(p, dict)]
        relations = (
            self.memory.relation_summary(peer_ids)
            if self.memory is not None and hasattr(self.memory, "relation_summary")
            else []
        )
        dt_ctx = {
            k: v
            for k, v in (
                ("scars", canonical.get("scars")),
                ("lore", canonical.get("lore_attractors")),
                ("culture", canonical.get("culture_lines")),
                ("inherited", canonical.get("inherited_lines")),
                ("rumors", canonical.get("rumor_lines")),
            )
            if v
        }
        payload = {"recent_own_actions": recent, "room": loc.get("name"), "memories": self.memories,
                   "resources": canonical.get("resources"), "options": menu}
        if relations:
            payload["peer_relations"] = relations
        if dt_ctx:
            payload["deep_time"] = dt_ctx
        for key in ("office_lines", "board_lines", "contests"):
            if canonical.get(key):
                payload[key] = list(canonical[key])[:8]
        user = json.dumps(payload, sort_keys=True, default=str)[:5000]
        from .llm_client import build_choice_schema
        from .model_tier import tier_for
        from .reason_codes import instruction as reason_instruction
        from .reason_codes import parse_choice

        # T-4 (SPEC R2): a typed {choice, reason_code} from the closed enum, instead of six free words.
        instruction = (self.system + " Choose exactly ONE option by its index from `options`. Prefer actions unique to your role "
                       "over LOOK, INSPECT and WAIT. Use `memories` (facts you observed earlier). "
                       "Vary your actions; never pick the same option three times in a row. "
                       + reason_instruction())

        tier = tier_for(menu)
        self._last_tier = tier
        self.stats_tier = getattr(self, "stats_tier", {})
        self.stats_tier[tier] = self.stats_tier.get(tier, 0) + 1
        from .inference_scheduler import SchedulerAbstain

        try:
            with self.inference_class_scope(self._turn_class(canonical)):
                if os.environ.get("NOEMA_INFERENCE_MODE", "cloud_first").strip().lower() == "local_first":
                    data = self._chat(
                        instruction,
                        user,
                        num_predict=60,
                        tier=tier,
                        response_format=build_choice_schema(len(menu)),
                    )
                else:
                    data = self._chat(instruction, user, num_predict=60, tier=tier)
        except SchedulerAbstain:
            # R3: the model abstains, exactly as when it gives no usable choice; the turn is not a model turn.
            self.stats_sched_abstain = getattr(self, "stats_sched_abstain", 0) + 1
            return None
        # local_first: the schema already enforced the enum. cloud_first: free text, so check it here.
        # Either way an invalid answer returns None, and decide() takes the existing _role_fallback chain.
        checked = parse_choice(data, len(menu))
        if not checked.ok:
            self.stats_choice_rejected = _bump(getattr(self, "stats_choice_rejected", None), checked.rejected)
            return None
        # Private cognition (R8): counted for the session line, never put on the proposal or the turn line.
        self.stats_reason_codes = _bump(getattr(self, "stats_reason_codes", None), checked.reason_code)
        return _proposal(options[checked.index], self.default_args, self.memory)

    def _idle_exit(self, canonical, action, target=None):
        """Recover only from a stationary, non-productive observation cycle."""
        from noema_client.types import ActionProposal

        idle = {"LOOK", "INSPECT", "OBSERVE", "WAIT"}
        history = getattr(self, "turn_log", [])[-5:]
        loc = canonical.get("location") or {}
        room = loc.get("room_id")
        resources = canonical.get("resources") or {}
        energy = resources.get("energy")
        offers = [o for o in canonical.get("affordances") or [] if isinstance(o, dict)]
        moves = [o for o in offers if (o.get("action") or o.get("verb")) == "MOVE"]
        read_only = {"LOOK", "INSPECT", "OBSERVE"}
        cycle = canonical.get("cycle")
        # Free observations of different subjects can otherwise hold a cycle forever
        # while every exit is unavailable. Yield one ordinary WAIT, then resume.
        # This neither opens a route nor assumes the WAIT will commit a cycle.
        if (action in read_only and len(history) == 5 and room and type(cycle) is int
                and (not self.allowed or "WAIT" in self.allowed)
                and all(type(resources.get(k)) in (int, float) and math.isfinite(resources[k])
                        and resources[k] >= 0 for k in ("energy", "attention", "compute"))
                and moves and all(o.get("available") is False for o in moves)
                and any((o.get("action") or o.get("verb")) == "WAIT"
                        and o.get("available") is True for o in offers)
                and all(t["room"] == room and t.get("cycle") == cycle and t["action"] in read_only
                        and all(t["budgets"].get(k) == resources.get(k)
                                for k in ("energy", "attention", "compute")) for t in history)):
            return ActionProposal(action="WAIT")
        if (action not in idle or len(history) < 5 or not room or not canonical.get("self")
                or self.allowed and "MOVE" not in self.allowed
                or type(energy) not in (int, float) or not math.isfinite(energy)
                or not _energy_after_move_ok(canonical, self.explorer)
                or any(t["room"] != room or t["action"] not in idle
                       or t["source"] in ("pending_wait", "claim_wait", "guard")
                       or t["budgets"].get("energy") != energy for t in history)):
            return None
        # Do not replace ongoing investigations of different subjects.
        subjects = {t["target"] for t in history if t["action"] == "INSPECT"}
        if len(subjects) > 1 or (action == "INSPECT" and target and target not in subjects):
            return None
        exits = {e["direction"]: e["to_room_id"] for e in loc.get("exits") or []
                 if isinstance(e, dict) and e.get("direction") and e.get("to_room_id")}
        routes = {}
        for offer in canonical.get("affordances") or []:
            if not isinstance(offer, dict) or (offer.get("action") or offer.get("verb")) != "MOVE":
                continue
            direction = offer.get("target_id")
            cost = offer.get("requires")
            if (direction in exits and offer.get("available") is True and isinstance(cost, dict)
                    and "energy" in cost and all(type(v) in (int, float) and math.isfinite(v) and v >= 0
                        and type(resources.get(k)) in (int, float) and math.isfinite(resources[k])
                        and resources[k] >= v for k, v in cost.items())):
                routes[exits[direction]] = direction
        if not routes:
            return None
        # Spread equally valid choices by controller, without inventing destinations.
        import hashlib

        def rank(destination):
            return hashlib.sha256(f"{canonical['self']}:{room}:{destination}".encode()).digest()

        goal = min(routes, key=rank)
        return ActionProposal(action="MOVE", target_id=routes[goal])

    def _loop_break_move(self, context):
        """MOVE needs a direction (bare MOVE is INVALID_PROPOSAL); take the least recently seen exit."""
        from noema_client.types import ActionProposal

        loc = (context.get("canonical") or {}).get("location") or {}
        allowed = getattr(self, "allowed", frozenset())
        if allowed and "MOVE" not in allowed:  # operator tier may not move (OPERATOR-MAINT-EVOLVE §1)
            return ActionProposal(action="WAIT")
        if not _can_afford_move(context.get("canonical") or {}):
            # A MOVE the engine will refuse is not a loop break. Neither is a LOOK at attention 0 (D-100: m02 sent 109
            # such LOOKs); WAIT restores 2 attention and burns cargo for energy.
            return ActionProposal(action="LOOK" if _can_afford_look(context.get("canonical") or {}) else "WAIT")
        exits = {e.get("to_room_id"): e.get("direction") for e in loc.get("exits") or [] if isinstance(e, dict) and e.get("direction")}
        if not exits:
            return ActionProposal(action="WAIT")
        rooms = sorted(r for r in exits if r)
        if self.world_map is not None:
            goal = self.world_map.least_recent(rooms)
        else:
            # T-1: independent mode has no shared map (D-125). Without one every loop break took the alphabetically
            # first exit, and m03 flipped between two rooms. This session's own turn log is private to the resident.
            goal = _least_recent_in_log(rooms, getattr(self, "turn_log", []))
        return ActionProposal(action="MOVE", target_id=exits.get(goal) or sorted(exits.values())[0])

    def _restricted_exits(self, canonical: dict) -> set[str]:
        """Honor current unavailable MOVE offers and D-104 refusal memory.

        Older Workers kept restricted exits available, so m06 repeated a refused route.
        Retain that refusal guard for ACCESS_DURATION_CYCLES; explicit unavailability
        is decision-local and needs no failed attempt before routing respects it.
        """
        closed = getattr(self, "restricted_exits", None)
        if closed is None:
            closed = self.restricted_exits = {}
        last, self._last_move = getattr(self, "_last_move", None), None
        here = (canonical.get("location") or {}).get("room_id")
        cycle = canonical.get("cycle")
        if not isinstance(cycle, int):
            cycle = getattr(self, "last_cycle", None)
        # Current canonical availability takes precedence over remembered topology.
        # Keep this observation-local: a later available offer reopens the route.
        unavailable = {
            offer["target_id"] for offer in canonical.get("affordances") or []
            if isinstance(offer, dict)
            and (offer.get("action") or offer.get("verb")) == "MOVE"
            and offer.get("available") is False
            and isinstance(offer.get("target_id"), str)
        }
        if last and here and last[0] == here:
            consequence = str(canonical.get("last_consequence") or "").lower()
            if RESTRICTED_ROUTE in consequence and isinstance(cycle, int):
                closed[last] = cycle + ACCESS_DURATION_CYCLES
                print(json.dumps({"restricted_exit": {"room": here, "direction": last[1], "until_cycle": closed[last]}}),
                      flush=True)
            elif consequence == "that route is unavailable.":
                # A refreshed observation can still advertise the refused exit. Skip it for this decision.
                unavailable.add(last[1])
        if isinstance(cycle, int):
            for key in [k for k, until in closed.items() if cycle > until]:
                del closed[key]
        return unavailable | {direction for room, direction in closed if room == here}

    def _hidden_verbs(self) -> set[str]:
        """Planner-only verbs: neither the model nor the fallback may pick them (D-051, S11, D-059, D-067, RFC-0141 §2, P01)."""
        verbs = getattr(self, "verbs", ())
        return (
            {"SUPPLY", "CONTRACT_POST", "SANCTION", "TRADE", "ORG_OFFICE_ACT"}
            | ({"MESSAGE"} if "ORG_CREATE" in verbs else set())
        )

    def _role_fallback(self, context, options):
        """Scripted choice that still honours the role: unique verbs first, then MOVE, then anything allowed."""
        tried = {(r["action"], r.get("target")) for r in self.recent[-3:]}
        hidden = self._hidden_verbs()
        options = [o for o in options if o["action"] not in hidden]
        from .planner import SHARED

        for tier in (lambda o: o["action"] not in SHARED, lambda o: o["action"] == "MOVE", lambda o: True):
            for opt in options:
                if tier(opt) and (opt["action"], opt.get("target_id")) not in tried:
                    prop = _proposal(opt, self.default_args, self.memory)
                    if prop is not None and not _needs_text(prop.action, prop.arguments):
                        return prop
        last = self.fallback.decide(context)
        act = getattr(last, "action", None)
        allowed = getattr(self, "allowed", None)
        if act == "CONVERT":
            # D-100: the generic adapter reads raw affordances, so it would send a CONVERT the engine marks unavailable,
            # and without its convert_mode (D-097). Send the role menu's CONVERT, which honours `available`, or WAIT.
            from noema_client.types import ActionProposal

            conv = next((o for o in _options(context.get("canonical") or {}, frozenset(allowed or ()))
                         if o["action"] == "CONVERT"), None)
            prop = _proposal(conv, self.default_args, self.memory) if conv is not None else None
            return prop if prop is not None else ActionProposal(action="WAIT")
        # D-071: the generic adapter ignores the role; m05 (speaker) fell back to ORG_MEMBER_REMOVE (leave the
        # Compact) and ORG_OFFICE_VACATE (quit its Notice office). Off-role verbs become WAIT too.
        # D-085: so does a textless MESSAGE/SHOUT/BOARD, which the engine always refuses.
        if act in hidden or (allowed and act not in allowed) or _needs_text(act, getattr(last, "arguments", None)):
            # D-068: the generic adapter reads raw affordances, so it re-offered the founder's MESSAGE (183 sends).
            from noema_client.types import ActionProposal

            return ActionProposal(action="WAIT")
        if act == "REFINE" and not any(o["action"] == "REFINE" for o in _options(context.get("canonical") or {},
                                                                               frozenset(allowed or ()))):
            # D-102: the same raw-affordance gap. A REFINE the menu hid is one the engine marks unavailable.
            from noema_client.types import ActionProposal

            return ActionProposal(action="WAIT")
        return last

    def _update_charter(self, canonical: dict, role: str) -> None:
        """Only current canonical identity can enable a local behavioral charter.

        The pinned hosted client currently omits genesis evidence. Configuration
        alone must not fill that gap or silently authorize a different identity.
        """
        from .charters import load_active_charter

        self.active_charter = None
        self.charter_state = "inactive"
        mind = getattr(self, "charter_config_dir", None) or getattr(self, "mind_dir", None)
        if mind is None:
            return
        world = canonical.get("world_id") or canonical.get("world")
        genesis = canonical.get("genesis_id")
        player = canonical.get("self")
        if not isinstance(genesis, str) or not genesis:
            self.charter_state = "missing_genesis_evidence"
            return
        if not all(isinstance(value, str) and value for value in (player, world)):
            return
        self.active_charter = load_active_charter(mind, role, player, world, genesis)
        if self.active_charter is not None:
            self.charter_state = "active"

    def _publish_phase2_status(self, canonical: dict | None = None) -> bool:
        """Publish only bounded aggregates from the explicitly selected current scope."""
        if not getattr(self, "phase2_enabled", False):
            return True
        from .dashboard.agency import project_phase2, summarize_phase2_agenda
        from .rsi import atomic_write_json
        from .scope import PersistenceScope
        path = self._phase2_base_mind / "agency-status.json"
        raw = {}
        try:
            valid = (canonical is not None and self.persistence_scope is not None
                     and self.active_charter is not None
                     and self.phase2_state not in ("session_scope_changed", "missing_scope_evidence")
                     and PersistenceScope.from_canonical(canonical, **self._phase2_inputs) == self.persistence_scope)
            if valid and self.agenda_manager is not None:
                raw = summarize_phase2_agenda({"steps": [step.to_dict() for step in self.agenda_manager.steps]})
                from .relationships import evaluate_relationships
                rows = self.memory.db.execute(
                    "SELECT player_id,note,sign,sequence FROM relations "
                    "ORDER BY sequence DESC,player_id,note,sign LIMIT 2048").fetchall()
                relationships = evaluate_relationships(rows, sequence=canonical.get("sequence"))
                raw["relationships"] = {"status": "INFERRED", "categories": {
                    "cooperation": sum(r["category"] == "SUPPORTING_EVIDENCE" for r in relationships),
                    "conflict": sum(r["category"] in ("CONTESTED_EVIDENCE", "OPPOSING_EVIDENCE") for r in relationships),
                    "unknown": sum(r["category"] not in ("SUPPORTING_EVIDENCE", "CONTESTED_EVIDENCE", "OPPOSING_EVIDENCE") for r in relationships)}}
                gate = getattr(self, "inference_admission", None)
                if gate is not None:
                    stats = gate.telemetry()
                    if stats["status"] == "OBSERVED":
                        raw["admission"] = {"status": "queued" if stats["queued"] else "admitted" if stats["active"] else "idle",
                                            "waiting_count": stats["queued"], "active_count": stats["active"]}
            if not raw and not path.exists():
                return True  # Missing evidence must not initialize a legacy cognition store.
            if path.is_symlink():
                raise ValueError("unsafe pulse path")
            atomic_write_json(path, project_phase2(raw))
            return True
        except Exception:
            self.phase2_state = "telemetry_unavailable"
            return False

    def _phase2_shared_route(self, ctx):
        """One legal observation-grounded hop, never a remote repair proposal."""
        if (ctx.role_name != "custodian" or self.shared_projects is None or self.world_map is None
                or (self.allowed and "MOVE" not in self.allowed)):
            return None
        from .memory import claim_scope
        import math

        resources = ctx.canonical.get("resources") or {}
        energy = resources.get("energy")
        if type(energy) not in (int, float) or not math.isfinite(energy) or not _can_afford_move(ctx.canonical):
            return None
        loc = ctx.canonical.get("location") or {}
        here = loc.get("room_id")
        exits = {e.get("to_room_id"): e.get("direction") for e in loc.get("exits") or [] if isinstance(e, dict)}
        distances = self.world_map.distances(here) if here else {}
        scope = claim_scope(ctx.canonical)
        claimed = set(self.world_map.active_claims(int(ctx.seq), exclude_member=self.self_id,
                      **({"scope": scope} if scope else {})))
        candidates = [p for p in self.shared_projects.current_rows(current_seq=int(ctx.seq))
                      if p["status"] == "active" and p["room_id"] != here
                      and p["target_id"] not in claimed and 0 < distances.get(p["room_id"], 10000) <= 8]
        for project in sorted(candidates, key=lambda p: (distances[p["room_id"]], p["condition"], p["project_id"])):
            hop = self.world_map.next_hop(here, project["room_id"])
            direction = exits.get(hop)
            if not direction:
                continue
            for option in ctx.options:
                if option.get("action") != "MOVE" or option.get("target_id") not in (direction, hop):
                    continue
                costs = (option.get("raw") or {}).get("requires")
                if (not isinstance(costs, dict) or not costs or len(costs) > 8
                        or any(k not in ("energy", "attention", "compute")
                               or type(v) not in (int, float) or not math.isfinite(v) or v < 0
                               or type(resources.get(k)) not in (int, float)
                               or not math.isfinite(resources[k]) or resources[k] < v for k, v in costs.items())):
                    continue
                self.last_playbook_state = "PROJECT_ROUTE_SHARED"
                return _proposal(option, self.default_args, self.memory,
                                 world_map=self.world_map, canonical=ctx.canonical)
        return None

    def _phase2_plan(self, ctx):
        """Project, persist, then execute at most one current legal goal action.

        Unattended governance publication is on hold outside Phase II as well.
        `OrinAdapter.phase2_enabled` defaults to False (and CLI `--agency-phase2`
        stays fail-closed with exit 4). Scoped charters and the steward path are
        unchanged.
        """
        from noema_client.types import ActionProposal
        from .playbooks import run_role_playbook
        from .project_planner import install_projects, project_goal, proposal_matches_goal
        from .strategy import institutional_projection
        manager = self.agenda_manager
        if self.shared_projects is not None:
            self.shared_projects.observe(ctx.canonical, ctx.role_name)
        projection = institutional_projection(ctx.canonical, ctx.role_name, ctx.traits, options=ctx.options)
        self.institutional_assessment = projection["assessment"]
        install_projects(manager, projection["projects"], int(ctx.seq))
        resources = ctx.canonical.get("resources")
        selected = project_goal(manager, int(ctx.seq), resources)
        current_budgets = resources if isinstance(resources, dict) else {}
        self._selected_project_goal = selected
        self.last_playbook_state = "STEWARD_BLOCKED" if projection["projects"] else "STEWARD_OBSERVE"
        proposal = None
        if selected is not None:
            result = run_role_playbook(ctx)
            if result is not None:
                if proposal_matches_goal(selected, result.proposal, ctx.options, observed_budgets=current_budgets):
                    proposal = result.proposal
            else:
                # Reuse the existing official-client conversion for simple work.
                # Social/contract/equipment arguments still require their grounded playbook.
                for option in ctx.options:
                    if option.get("action") not in ("REPAIR", "RESTORE", "REMEDIATE", "INSPECT", "ATTEST"):
                        continue
                    candidate = _proposal(option, self.default_args, self.memory,
                                          world_map=self.world_map, canonical=ctx.canonical)
                    if proposal_matches_goal(selected, candidate, ctx.options, observed_budgets=current_budgets):
                        proposal = candidate
                        break
            if proposal is not None:
                prefix = "PROJECT_WORK:" if selected.project.get("project_id") else "AGENDA_WORK:"
                self.last_playbook_state = prefix + selected.goal_kind
        if proposal is None and not projection["projects"]:
            proposal = self._phase2_shared_route(ctx)
        manager.save(self.mind_dir, held_tracks=self.held_tracks,
                     build_room=getattr(self, "build_room", None), updated_seq=int(ctx.seq))
        if not self._publish_phase2_status(ctx.canonical):
            return None
        return proposal if proposal is not None else ActionProposal(action="WAIT")

    def _plan(self, context, options):
        """Remember what is observed, then route if this room offers none of the role's verbs."""
        from .planner import facts_from

        canonical = context.get("canonical") or {}
        loc = canonical.get("location") or {}
        room = loc.get("room_id")
        seq = canonical.get("sequence")
        if self.world_map is not None and room:
            res = canonical.get("resources") or {}
            if hasattr(self.world_map, "locate"):
                self.world_map.locate(canonical.get("self") or getattr(self, "self_id", None), room,
                                      res.get("energy"), res.get("storage"), seq)
            if hasattr(self.world_map, "record_work") and "ORG_CREATE" not in self.verbs:  # founder org offers are everywhere
                self.world_map.record_work(canonical.get("self") or getattr(self, "self_id", None), room,
                                           _role_work(canonical, self.verbs), seq)
            self.world_map.observe(room, loc.get("name"), seq, [e.get("to_room_id") for e in loc.get("exits") or [] if isinstance(e, dict)],
                                   [str(a.get("operation") or a.get("action") or "").upper() for a in canonical.get("affordances") or []
                                    if isinstance(a, dict) and (a.get("available") is not False or _budget_blocked(a))])
            if hasattr(self.world_map, "observe_deep_time"):
                dt_obs = self.world_map.observe_deep_time(room, canonical)
                seen = getattr(self, "deep_time_seen", None)
                if isinstance(seen, dict):
                    if dt_obs.get("scars"):
                        seen["scars"] = seen.get("scars", 0) + int(dt_obs["scars"])
                    if dt_obs.get("lore"):
                        seen["lore"] = seen.get("lore", 0) + int(dt_obs["lore"])
                    if dt_obs.get("culture"):
                        seen["culture"] = seen.get("culture", 0) + int(dt_obs["culture"])
                    if canonical.get("inherited_lines"):
                        seen["inherited"] = seen.get("inherited", 0) + len(canonical.get("inherited_lines") or [])
            if hasattr(self.world_map, "observe_market_and_equipment"):
                self.world_map.observe_market_and_equipment(
                    room,
                    canonical.get("self") or getattr(self, "self_id", None),
                    canonical,
                )
            if hasattr(self.world_map, "observe_shared_work"):
                self.world_map.observe_shared_work(
                    room,
                    canonical.get("self") or getattr(self, "self_id", None),
                    canonical,
                )
            if hasattr(self.world_map, "observe_org_vaults"):
                # #355: the founder and notice holder cannot see the treasury they post contracts from, and
                # each view lists only its own room's open contracts while the engine caps the whole org.
                self.world_map.observe_org_vaults(canonical.get("self") or getattr(self, "self_id", None), canonical)
                self.world_map.observe_org_contracts(room, canonical)
        if self.memory is not None:
            facts = facts_from(canonical)
            if self.evidence_store is not None:
                from .typed_memory_writers import record_observation_evidence

                typed_facts = list(facts)
                for ent in loc.get("entities") or canonical.get("entities") or []:
                    cls = isinstance(ent, dict) and ent.get("entity_type") == "INFRASTRUCTURE" and (
                        ent.get("infra_type") or str(ent.get("label") or "").replace("-", "_"))
                    if cls and not ent.get("in_progress"):
                        typed_facts.append(("built", str(cls)))
                record_observation_evidence(
                    self.memory, canonical, typed_facts,
                    validator=self._validated_phase2_scope,
                    evidence_store=self.evidence_store,
                )
            for kind, text in facts:
                self.memory.remember(text, kind=kind, room=room, sequence=seq)
            self.memory.mark_stale(kind="offer", room=room, keep={t for k, t in facts if k == "offer"}, sequence=seq)
            self._record_social_evidence(canonical, seq)
            for ent in loc.get("entities") or canonical.get("entities") or []:
                cls = isinstance(ent, dict) and ent.get("entity_type") == "INFRASTRUCTURE" and (
                    ent.get("infra_type") or str(ent.get("label") or "").replace("-", "_"))
                if cls and not ent.get("in_progress"):
                    self.memory.remember(str(cls), kind="built", room=room, sequence=seq)
            self.memories = self.memory.recall(" ".join([str(loc.get("name") or "")] + sorted(self.verbs)))
            self.stats_mem += len(self.memories)
        from .playbooks import PlaybookContext, run_role_playbook

        role_name = str(getattr(getattr(self, "health", None), "role", "") or "").rsplit("-", 1)[-1]
        knobs_now = getattr(self, "policy_knobs", None) or {}
        traits_now = getattr(self, "persona_traits", None) or {}
        mgr = getattr(self, "agenda_manager", None)
        charter = getattr(self, "active_charter", None)
        if mgr is not None and hasattr(mgr, "bind") and (charter is not None or getattr(mgr, "binding", None)):
            # Legacy agendas remain usable with the current SDK, which has no genesis.
            # Explicitly activated or previously bound goals require fresh identity.
            mgr.bind(canonical)
        planner = getattr(self, "goal_planner", None)
        if planner is not None and mgr is not None and seq is not None and not getattr(self, "phase2_enabled", False):
            # T-7 (R6): at a goal boundary the model may propose the next goal. A rejected or failed proposal
            # leaves the agenda alone, so the deterministic refresh below decides exactly as before.
            try:
                planner.maybe_plan(self, canonical, mgr, role=role_name, seq=int(seq), turn=sum(self.stats.values()))
            except Exception:
                counts = getattr(planner, "counts", None)
                if isinstance(counts, dict):
                    counts["error"] = counts.get("error", 0) + 1
        refreshed = mgr is not None and seq is not None and mgr.needs_refresh(
            sum(self.stats.values()), int(seq), observed_budgets=canonical.get("resources"))
        if refreshed:
            mgr.refresh(
                role=role_name,
                canonical=canonical,
                world_map=self.world_map,
                traits=traits_now,
                current_seq=int(seq),
                turn_count=sum(self.stats.values()),
                me=getattr(self, "self_id", None),
            )
        if charter is not None and mgr is not None:
            from .strategy import apply_strategy, evaluate_strategy

            summary = evaluate_strategy(canonical, charter, traits_now)
            previous = getattr(mgr, "strategy", None) or {}
            if refreshed or summary["event_fingerprint"] != previous.get("event_fingerprint"):
                apply_strategy(mgr, summary, canonical)
                mgr.set_strategy(summary)
                if getattr(self, "mind_dir", None) is not None:
                    mgr.save(self.mind_dir, held_tracks=getattr(self, "held_tracks", []),
                             build_room=getattr(self, "build_room", None), updated_seq=int(seq or 0))
        ctx = PlaybookContext(
            adapter=self,
            canonical=canonical,
            options=options,
            role_name=role_name,
            room_id=room,
            seq=seq,
            knobs=knobs_now,
            traits=traits_now,
        )
        if getattr(self, "phase2_enabled", False):
            return self._phase2_plan(ctx)
        res = run_role_playbook(ctx)
        self.last_playbook_state = res.state if res is not None else None
        return res.proposal if res is not None else None

    def _record_social_evidence(self, canonical: dict, seq) -> None:
        """Record observed co-located peer / rumor evidence into memory.db relations table."""
        if self.memory is None or not hasattr(self.memory, "note_player"):
            return
        cons = str(canonical.get("last_consequence") or "")
        low = cons.lower()
        for peer in canonical.get("players_here") or []:
            if not isinstance(peer, dict):
                continue
            pid = str(peer.get("player_id") or "")
            handle = str(peer.get("handle") or "")
            if not pid or not handle or handle.lower() not in low:
                continue
            if any(w in low for w in ("supplied", "repaired", "corroborated", "agreed", "welcomed", "shared", "vested")):
                self.memory.note_player(pid, cons[:180], sign=1, sequence=seq)
            elif any(w in low for w in ("refused", "contested", "broken", "denied", "disrupted")):
                self.memory.note_player(pid, cons[:180], sign=-1, sequence=seq)
        for line in canonical.get("rumor_lines") or []:
            txt = str(line or "")
            if txt.startswith("You heard a report from "):
                who = txt.removeprefix("You heard a report from ").rstrip(".")
                if who and who != "an unknown source":
                    # Hearing from a source establishes contact, not its reliability.
                    self.memory.note_player(who, txt[:180], sign=0, sequence=seq)

    def decide(self, context):
        self.outcome_capacity_declined = False
        from .nvtx_trace import nvtx_range
        from .planner import has_role_verb

        if getattr(self, "phase2_enabled", False) and getattr(self, "stop", None) is not None:
            try:
                self._check_phase2_stop()
            except RuntimeError:
                self.phase2_state = "stopped"
                return None
        raw_canonical = context.get("canonical") or {}
        self._cycle_wait_observe(raw_canonical)
        if getattr(self, "phase2_enabled", False) and getattr(self, "_phase2_session_scope", None) is not None:
            from .scope import PersistenceScope

            try:
                observed_scope = PersistenceScope.from_canonical(raw_canonical, **self._phase2_inputs)
                if observed_scope != self._phase2_session_scope:
                    raise ValueError("scope changed during report")
                sequence = raw_canonical.get("sequence")
                if (isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0
                        or sequence < self._phase2_sequences.get(observed_scope, -1)):
                    raise ValueError("missing or regressing report observation")
            except (ValueError, TypeError):
                # Keep the original report's stores for final reconciliation. Opening
                # a new namespace here could pair old replies with new proposals.
                self.active_charter = None
                self.phase2_state = "session_scope_changed"
                self._publish_phase2_status()
                return None
        if not self._bind_phase2(raw_canonical):
            self.stats["scope_wait"] = self.stats.get("scope_wait", 0) + 1
            self.last_playbook_state = "SCOPE_BLOCKED"
            self._publish_phase2_status()
            return None
        self.self_id = raw_canonical.get("self") or getattr(self, "self_id", None)
        if getattr(self, "phase2_enabled", False):
            self._phase2_session_scope = self.persistence_scope
        role_name = str(getattr(getattr(self, "health", None), "role", "") or "").rsplit("-", 1)[-1]
        self._update_charter(raw_canonical, role_name)
        if getattr(self, "phase2_enabled", False) and getattr(self, "active_charter", None) is None:
            self.phase2_state = "charter_approval_required"
            self._publish_phase2_status()
            return None
        if self.on_turn is not None:
            self.cohort_ids = self.on_turn(self.self_id)
        if getattr(self, "phase2_enabled", False) and _needs_reentry(raw_canonical):
            self.phase2_state = "world_entry_required"
            self._publish_phase2_status()
            return None
        journal = getattr(self, "outcome_journal", None)
        if journal is not None and not getattr(journal, "has_capacity", True):
            return self._stop_for_outcome_capacity()
        prior_stats = self.stats.copy() if journal is not None else None
        avoided = self._restricted_exits(raw_canonical)
        if avoided:
            # Every route, loop break, menu and fallback below reads this decision-local
            # observation. Close explicitly unavailable and remembered refused exits in it.
            context = {**context, "canonical": _without_exits(raw_canonical, avoided)}
        options = self._menu(context)
        source = "model"
        s4_wait = False
        reenter = _needs_reentry(context.get("canonical") or {})
        proposal = None
        if not reenter:
            try:
                with nvtx_range("playbook_plan"):
                    proposal = self._plan(context, options)
            except Exception as exc:  # memory must never stall a turn
                print(json.dumps({"memory_error": type(exc).__name__}), flush=True)
                proposal = None
                if getattr(self, "active_charter", None) is not None:
                    from noema_client.types import ActionProposal

                    # An opted-in strategic controller must not replace a failed
                    # grounded plan with unconstrained activity or a wandering loop.
                    self.last_playbook_state = "STEWARD_BLOCKED"
                    proposal = ActionProposal(action="WAIT")
        if getattr(self, "phase2_enabled", False) and proposal is None:
            # A missing grounded plan or failed public pulse is abstention, not
            # permission to replace it with model activity or legacy wandering.
            self.last_playbook_state = "STEWARD_BLOCKED"
            return None
        selectable_verbs = (self.verbs | set(self.supply or ())) - self._hidden_verbs()
        if reenter:
            # D-098: the engine deleted this Player mid-session (a TOOBIG save drops admin-minted agents, Noema#986)
            # and refuses every verb with "Enter the world first." until it re-enters; the client never does.
            # Skip the planner too: the observation is the entry room with default budgets, not this Player's state.
            from noema_client.types import ActionProposal

            source, proposal = "reenter", ActionProposal(action="ENTER_WORLD")
            self.last_playbook_state = None
            self.stats["reenter"] = self.stats.get("reenter", 0) + 1
        elif proposal is not None:
            source = "planner"
            self.stats["planner"] += 1
        elif not has_role_verb(options, selectable_verbs):
            # D-042: nothing in role on offer; the model can only pick LOOK/WAIT/MOVE/INSPECT. Script it.
            # D-044: walk toward the role's goal room first (the dwell gate made idle WAITs loop in place);
            # WAIT only when there is no route or the move is unaffordable.
            from noema_client.types import ActionProposal

            from .planner import route

            canonical = context.get("canonical") or {}
            hidden = self._hidden_verbs()
            goal = self.supply if (self.supply and _hold_empty(canonical)) else self.verbs
            direction = None
            stay = set(goal) - STAY_EXEMPT - hidden
            if _offered_here(canonical, stay, done=self._published_subjects(), hidden=hidden):
                # S4: the role verb is here, only unaffordable now (filtered from options). WAIT refuels in place;
                # m03 walked away from relay-quarter REPAIR at energy 3 every time it arrived.
                s4_wait = True
            elif (self.world_map is not None and "ORG_CREATE" not in self.verbs
                    and _can_afford_move(canonical) and (not self.allowed or "MOVE" in self.allowed)
                    and _energy_after_move_ok(canonical, self.explorer)):
                # The founder (ORG_CREATE) stays put: its raw org offers are everywhere and get filtered.
                direction = route(
                    canonical,
                    self.world_map,
                    _route_verbs(set(goal) - hidden),
                    explorer=self.explorer,
                    me=getattr(self, "self_id", None),
                    current_seq=canonical.get("sequence"),
                )
            proposal = ActionProposal(action="MOVE", target_id=direction) if direction else ActionProposal(action="WAIT")
            source = "idle_skip"
            self.stats["idle_skip"] = self.stats.get("idle_skip", 0) + 1
        else:
            try:
                proposal = self._ask(context, options)
            except Exception:
                proposal = None
        if source in ("planner", "idle_skip", "reenter"):
            pass
        elif proposal is not None:
            self.stats["model"] += 1
        else:
            source = "fallback"
            self.stats["fallback"] += 1
            proposal = self._role_fallback(context, options)
        welcome = proposal is getattr(self, "_welcome_proposal", None)
        proposal = _with_memory_ref(proposal)  # D-163, before the pending check and the journal see it
        if self._pending(raw_canonical, proposal, {"welcome": welcome}):
            from noema_client.types import ActionProposal

            source, proposal = "pending_wait", ActionProposal(action="WAIT")
            self.stats["pending_wait"] = self.stats.get("pending_wait", 0) + 1
        key = (getattr(proposal, "action", None), getattr(proposal, "target_id", None))
        if key[0] == "ORG_OFFICE_CREATE" and not _create_allowed(context.get("canonical") or {}, proposal):
            # D-066: hard gate. m01 created 30 Notice offices: each create named an office that already existed.
            from noema_client.types import ActionProposal

            source, proposal = "guard", ActionProposal(action="WAIT")
            key = ("WAIT", None)
        res_now = (context.get("canonical") or {}).get("resources") or {}
        att_now = res_now.get("attention")
        refuel_wait = (
            source == "planner"
            and key[0] == "WAIT"
            and (
                _wait_refuels(res_now)
                or (
                    isinstance(att_now, (int, float))
                    and att_now < 8
                    and getattr(self, "last_playbook_state", None)
                    in ("WAIT_ATTENTION", "WAIT_BUDGET_STARVED", "SURVEYOR_RECOVER_ATTENTION")
                )
            )
        )
        quiet_monitor = (source == "planner" and key[0] == "WAIT"
                         and getattr(self, "active_charter", None) is not None
                         and (getattr(self, "phase2_enabled", False) or
                              getattr(self, "last_playbook_state", None) in ("STEWARD_OBSERVE", "STEWARD_BLOCKED")))
        # T-1: an S4 WAIT stays beside its role work for up to s4_hold_turns turns in one room. Before, only planner
        # WAITs were exempt, so the repeat guard walked m02 off its work and spent the energy the WAITs restored.
        room_now = ((context.get("canonical") or {}).get("location") or {}).get("room_id")
        s4_hold = 0
        if (s4_wait and source == "idle_skip" and key == ("WAIT", None) and room_now
                and not getattr(self, "phase2_enabled", False)):
            held = _s4_held(getattr(self, "turn_log", []), room_now)
            if held < getattr(self, "s4_hold_turns", S4_HOLD_TURNS):
                s4_hold = held + 1
        recovery = None
        if (not getattr(self, "phase2_enabled", False) and not quiet_monitor and not s4_hold
                and not getattr(self, "active_charter", None)
                and source in ("planner", "model", "fallback", "idle_skip")
                and not (refuel_wait and (att_now is None or att_now < 8))):
            recovery = self._idle_exit(context.get("canonical") or {}, key[0], key[1])
        if recovery is not None:
            source, proposal = "loop_break", recovery
            self.stats["loop_break"] += 1
        elif (not getattr(self, "phase2_enabled", False)
                and len(self.recent) >= 2 and not refuel_wait and not quiet_monitor and not s4_hold
                and source not in ("reenter", "pending_wait")
                and all((r["action"], r.get("target")) == key for r in self.recent[-2:])):
            from noema_client.types import ActionProposal

            source = "loop_break"
            self.stats["loop_break"] += 1
            if _depleted(context.get("canonical") or {}):
                proposal = ActionProposal(action="WAIT")
            else:
                proposal = self._loop_break_move(context) if key[0] != "MOVE" else ActionProposal(
                    action="LOOK" if _can_afford_look(context.get("canonical") or {}) else "WAIT")
        # CW-1 (#423): the world commits a cycle only once every present Player has WAITed in it. After every
        # guard above and before the advisory claim, a resident that has not WAITed this cycle WAITs once.
        proposal, cw_replaced = self._cycle_wait_apply(raw_canonical, proposal, source)
        if cw_replaced is not None:
            source = "cycle_wait"
        canonical = context.get("canonical") or {}
        batch_cap = int((getattr(self, "policy_knobs", None) or {}).get("harvest_batch_target", HARVEST_MAX))
        if not hasattr(self, "_vault_seen"):
            self._vault_seen = {}
        _remember_vaults(self._vault_seen, canonical)
        proposal = _harvest_amount(proposal, canonical, max_batch=batch_cap, known_vaults=self._vault_seen)
        # Finish any speech inference before taking the shared SQLite write lock.
        proposal, speech_template = self._ground_speech(proposal, raw_canonical)
        action = str(getattr(proposal, "action", "") or "").upper()
        target = getattr(proposal, "target_id", None)
        claim = nullcontext((True, None))
        if (not getattr(self, "independent_mode", False)
                and self.world_map is not None and hasattr(self.world_map, "claim_target")
                and action in ("REPAIR", "RESTORE", "REMEDIATE", "CONTRACT_FULFILL", "INVESTIGATE")
                and target and self.self_id):
            # Advisory claims coordinate Controllers only. A lost claim is not permission
            # to duplicate work. Resolve before recent/telemetry/journal capture the proposal.
            from .memory import claim_scope

            scope = claim_scope(canonical)
            claim_args = (str(target), str(self.self_id), action, int(canonical.get("sequence") or 0))
            claim_scope_args = {"scope": scope} if scope else {}
            if journal is None:
                claim = nullcontext((self.world_map.claim_target(*claim_args, **claim_scope_args), None))
            elif hasattr(self.world_map, "tentative_claim"):
                claim = self.world_map.tentative_claim(*claim_args, **claim_scope_args)
            else:
                claim = nullcontext((False, None))
        with claim as (claimed, retain_claim):
            if not claimed:
                from noema_client.types import ActionProposal
                source, proposal = "claim_wait", ActionProposal(action="WAIT")
                speech_template = None
            if journal is not None:
                manager = getattr(self, "agenda_manager", None)
                step = manager.active_step(int(raw_canonical.get("sequence") or 0),
                                           observed_budgets=raw_canonical.get("resources")) if manager is not None and hasattr(manager, "active_step") else None
                receipt_id = journal.note(raw_canonical, proposal, metadata={
                    "welcome": proposal is getattr(self, "_welcome_proposal", None),
                    "goal_id": getattr(step, "step_id", None),
                    **({"speech_template": speech_template} if speech_template else {}),
                })
                if receipt_id is None:
                    self.stats.clear()
                    self.stats.update(prior_stats)
                    return self._stop_for_outcome_capacity()
                if (step is not None and hasattr(manager, "retain_for_receipt")
                        and manager.retain_for_receipt(step.step_id)
                        and getattr(self, "mind_dir", None) is not None):
                    # The client returns receipts at the session boundary. Retain
                    # the original reconciliation key across agenda refresh/expiry.
                    manager.save(self.mind_dir, held_tracks=getattr(self, "held_tracks", []),
                                 build_room=getattr(self, "build_room", None),
                                 updated_seq=int(raw_canonical.get("sequence") or 0))
            if retain_claim is not None:
                retain_claim()
        prop_args = getattr(proposal, "arguments", None) or {}
        rec_entry = {
            "action": getattr(proposal, "action", None),
            "target": getattr(proposal, "target_id", None),
        }
        if prop_args.get("phase"):
            rec_entry["phase"] = str(prop_args["phase"])
        self.recent = (self.recent + [rec_entry])[-40:]
        self._note_inspected(raw_canonical, proposal)
        self._last_move = _move_origin(raw_canonical, proposal)
        # D-117: selection records no publication, agreement, greeting or focus success.
        # The final proposal is journalled below and reconciled with actual client results.
        if str(getattr(proposal, "action", "") or "").upper() in ("MESSAGE", "SHOUT", "BOARD"):
            self._last_social_turn = sum(self.stats.values())
        canonical = (context.get("canonical") or {})
        cyc = canonical.get("cycle")
        if isinstance(cyc, int) and cyc > 0:
            self.last_cycle = cyc
        self.health.record_turn(
            verb=str(getattr(proposal, "action", "") or ""),
            used_workers_ai=bool(getattr(self, "_last_remote", False)),
            used_planner=source in ("planner", "idle_skip", "guard", "reenter"),
            used_local=bool(getattr(self, "_last_local", False)),
            used_local_s1=bool(getattr(self, "_last_local_s1", False)),
            source_sequence=int(canonical.get("sequence") or 0),
        )
        self._last_remote = False
        self._last_local = False
        self._last_local_s1 = False
        budgets_snap = {k: v for k, v in (canonical.get("resources") or {}).items()
                        if k in ("energy", "attention", "compute", "storage", "influence")}
        if hasattr(self, "turn_log"):
            from .shop_planner import count_unequipped_broken_tools

            self.turn_log.append({
                "seq": canonical.get("sequence"),
                "cycle": canonical.get("cycle"),
                "room": (canonical.get("location") or {}).get("room_id"),
                "action": getattr(proposal, "action", None),
                "target": getattr(proposal, "target_id", None),
                "source": source,
                "budgets": budgets_snap,
                "unequipped_broken_tools": count_unequipped_broken_tools(canonical),
                "consequence": canonical.get("last_consequence"),
                **({"s4": True} if s4_wait and source == "idle_skip" else {}),
            })
        shadow = self._shadow_consequence(raw_canonical, proposal)
        turn_line = {"turn": sum(self.stats.values()), "source": source,
                          "action": getattr(proposal, "action", None),
                          "target": getattr(proposal, "target_id", None),
                          "args_keys": sorted((getattr(proposal, "arguments", None) or {}).keys()),
                          "memories_used": len(self.memories),
                          "budgets": budgets_snap,
                          "tier": getattr(self, "_last_tier", None) if source == "model" else None,
                          "room": (canonical.get("location") or {}).get("room_id"),
                          "offered_supply": sorted({o["action"] for o in options} & set(self.supply or ())),
                          "blocked": sorted({str(a.get("action") or "").upper() + ":" + str(a.get("reason") or "")[:40]
                                              for a in canonical.get("affordances") or []
                                              if isinstance(a, dict) and a.get("available") is False
                                              and str(a.get("action") or "").upper() in (self.verbs | set(self.supply or ()))})[:4],
                          "offered_role": sorted({o["action"] for o in options} & self.verbs)}
        if source == "planner" and self.last_playbook_state:
            turn_line["step"] = self.last_playbook_state  # D-092: which playbook rule chose a planner turn
        if avoided:
            turn_line["avoided_exits"] = sorted(avoided)  # D-104
        if s4_hold and source == "idle_skip":
            turn_line["s4_hold"] = s4_hold  # T-1: this S4 WAIT's place in the run the repeat guard left alone
        if shadow is not None:
            turn_line["consequence"] = shadow  # C3 (#198): INFERRED estimate for the chosen action; telemetry only
        if cw_replaced is not None:
            turn_line["cycle_wait_replaced"] = cw_replaced  # CW-1: the verb the forced WAIT replaced
        self._cycle_wait_sent(raw_canonical, proposal, source)
        print(json.dumps(turn_line), flush=True)
        self._last_tier = None
        transition_log = getattr(self, "transition_log", None)
        if transition_log is not None:
            # D-078: opt-in, Controller-local. Logs the proposal as returned; must never stall a turn.
            try:
                transition_log.append(canonical=raw_canonical, proposal=proposal, source=source,  # as observed (D-104)
                                      **({"replaced": cw_replaced} if cw_replaced else {}))  # CW-1
            except Exception as exc:
                print(json.dumps({"transition_log_error": type(exc).__name__}), flush=True)
        self._welcome_proposal = None
        return proposal


def _create_allowed(canonical: dict, proposal) -> bool:
    """Only create an office the catalog lacks, by name, in the home org. Anything else is a duplicate."""
    from .offices import _home, missing
    from .planner import home_org

    home = home_org(canonical)
    args = getattr(proposal, "arguments", None) or {}
    name = args.get("display_name") or args.get("name")
    if not home or args.get("org_id") not in (None, home):
        return False
    offices = _home(canonical, home).get("offices")
    if not offices:
        return False  # observation without the home org's offices: everything would look missing
    existing = {str(o.get("display_name")) for o in offices if isinstance(o, dict)}
    return bool(name) and name not in existing and name in {n for n, _p in missing(canonical, home)}


def _subject_state_fingerprint(canonical: dict, subject_ref: str) -> str | None:
    """Compute a coarse observed state fingerprint for a subject so m04 supersedes only on real state deltas (T6/#160)."""
    loc = canonical.get("location") or {}
    ents = [e for e in (loc.get("entities") or canonical.get("entities") or []) if isinstance(e, dict)]
    ent = next((e for e in ents if str(e.get("entity_id") or "") == subject_ref), None)
    if ent is None and str(loc.get("room_id") or "") != subject_ref:
        scar = next(
            (s for s in (canonical.get("scars") or []) if isinstance(s, dict) and str(s.get("scar_id") or "") == subject_ref),
            None,
        )
        if scar is None:
            return None
        conf = scar.get("reconstruction_confidence")
        conf_s = f"{float(conf):.3f}" if isinstance(conf, (int, float)) and not isinstance(conf, bool) else "none"
        st = str(scar.get("status") or "").upper()
        strength = round(float(scar.get("strength") or 0.0), 2)
        return f"{subject_ref}|conf={conf_s}|status={st}|strength={strength}"
    cond_raw = ent.get("condition") if ent is not None else None
    cond_bucket = (int(cond_raw) // 20) * 20 if isinstance(cond_raw, (int, float)) else -1
    scar_count = len([s for s in (canonical.get("scars") or []) if isinstance(s, dict) and s.get("scar_id")])
    contest_count = len([c for c in (canonical.get("contests") or []) if isinstance(c, dict) and c.get("status") == "OPEN"])
    return f"{subject_ref}|cond={cond_bucket}|scars={scar_count}|contests={contest_count}"


def _finite_float(val) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _evidence_count_of(row: dict) -> int | None:
    ev = row.get("evidence_count")
    if isinstance(ev, (int, float)) and not isinstance(ev, bool):
        return int(ev)
    for key in ("evidence_ids", "sources"):
        seq = row.get(key)
        if isinstance(seq, list):
            return len(seq)
    return None


def _subject_confidence(canonical: dict, subject_ref: str) -> tuple[float | None, str, int | None]:
    """Extract observed (best_confidence, status_upper, max_evidence_count) for a subject."""
    best_conf: float | None = None
    best_ev: int | None = None
    status = ""
    rows: list[dict] = []
    for s in canonical.get("scars") or []:
        if isinstance(s, dict) and str(s.get("scar_id") or "") == subject_ref:
            rows.append(s)
    for r in canonical.get("records") or []:
        if isinstance(r, dict) and str(r.get("subject_ref") or "") == subject_ref:
            rows.append(r)
    for row in rows:
        for key in ("reconstruction_confidence", "reconstruction_fidelity", "fidelity", "confidence"):
            val = _finite_float(row.get(key))
            if val is not None and (best_conf is None or val > best_conf):
                best_conf = val
        ev = _evidence_count_of(row)
        if ev is not None and (best_ev is None or ev > best_ev):
            best_ev = ev
        st = str(row.get("status") or "").upper()
        if st:
            if not status or (status == "CONTESTED" and st != "CONTESTED"):
                status = st
    return best_conf, status, best_ev


def _subject_evidence_fingerprint(canonical: dict, subject_ref: str, proposal=None) -> str | None:
    """Record settled evidence/confidence level for a published/superseded subject (#355 / Noema-Specs#492)."""
    conf, status, ev = _subject_confidence(canonical, subject_ref)
    args = getattr(proposal, "arguments", None) if proposal is not None else None
    if isinstance(args, dict):
        for key in ("expected_confidence", "new_confidence", "reconstruction_confidence", "confidence", "reconstruction_fidelity", "fidelity"):
            val = _finite_float(args.get(key))
            if val is not None and (conf is None or val > conf):
                conf = val
        arg_ev = _evidence_count_of(args)
        if arg_ev is not None and (ev is None or arg_ev > ev):
            ev = arg_ev
        arg_st = str(args.get("new_status") or args.get("status") or "").upper()
        if arg_st:
            status = arg_st
    if conf is None and ev is None and not status:
        return None
    conf_s = f"{conf:.4f}" if conf is not None else "none"
    ev_s = str(ev) if ev is not None else "none"
    return f"{subject_ref}|conf={conf_s}|ev={ev_s}|status={status}"


def _recorded_subject_evidence(memory) -> dict[str, tuple[float | None, str, int | None]]:
    """Parse latest stored `subject_evidence` facts into subject_ref -> (conf, status, ev)."""
    if memory is None:
        return {}
    rows = memory.db.execute(
        "SELECT text FROM facts WHERE kind='subject_evidence' AND stale=0 ORDER BY coalesce(source_sequence, 0) ASC, id ASC"
    ).fetchall()
    out: dict[str, tuple[float | None, str, int | None]] = {}
    for (txt,) in rows:
        parts = str(txt or "").split("|")
        if len(parts) < 2 or not parts[0]:
            continue
        subj = parts[0]
        kv = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
        conf = None if kv.get("conf") in (None, "", "none") else _finite_float(float(kv["conf"]))
        ev = None if kv.get("ev") in (None, "", "none") else int(kv["ev"])
        status = str(kv.get("status") or "").upper()
        out[subj] = (conf, status, ev)
    return out


def _evidence_gain_subjects(canonical: dict, options: list[dict], memory) -> set[str]:
    """Return subject_refs where new evidence strictly raises confidence/evidence or resolves Contested (Rule 1)."""
    recorded = _recorded_subject_evidence(memory)
    gained: set[str] = set()
    # 1. Check live observed scars/records against previously recorded publication evidence.
    for subj, (rec_conf, rec_status, rec_ev) in recorded.items():
        live_conf, live_status, live_ev = _subject_confidence(canonical, subj)
        if live_conf is not None and rec_conf is not None and live_conf > rec_conf:
            gained.add(subj)
        elif live_ev is not None and rec_ev is not None and live_ev > rec_ev:
            gained.add(subj)
        elif rec_status == "CONTESTED" and live_status and live_status != "CONTESTED":
            gained.add(subj)
    # 2. Check RECONSTRUCT_SUPERSEDE affordances advertising strictly higher confidence/evidence than settled baseline.
    for opt in options or ():
        if not isinstance(opt, dict) or opt.get("action") != "RECONSTRUCT_SUPERSEDE":
            continue
        raw = opt.get("raw") or {}
        subj = raw.get("subject_ref")
        if not subj:
            continue
        subj = str(subj)
        live_conf, live_status, live_ev = _subject_confidence(canonical, subj)
        rec_conf, rec_status, rec_ev = recorded.get(subj, (None, "", None))
        base_confs = [c for c in (live_conf, rec_conf) if c is not None]
        base_conf = max(base_confs) if base_confs else None
        base_evs = [e for e in (live_ev, rec_ev) if e is not None]
        base_ev = max(base_evs) if base_evs else None

        cand_conf = None
        for key in ("expected_confidence", "new_confidence", "reconstruction_confidence", "confidence", "reconstruction_fidelity", "fidelity"):
            val = _finite_float(raw.get(key))
            if val is not None:
                cand_conf = val
                break
        cand_ev = _evidence_count_of(raw)
        cand_status = str(raw.get("new_status") or raw.get("status") or "").upper()

        if cand_conf is not None and base_conf is not None and cand_conf > base_conf:
            gained.add(subj)
        elif cand_ev is not None and base_ev is not None and cand_ev > base_ev:
            gained.add(subj)
        elif (live_status == "CONTESTED" or rec_status == "CONTESTED") and cand_status and cand_status != "CONTESTED" and rec_status != cand_status:
            gained.add(subj)
    return gained


def _changed_published_subjects(canonical: dict, memory, options: list[dict] | None = None) -> set[str]:
    """Return subject_refs eligible for RECONSTRUCT_SUPERSEDE by state delta (T6/#160) or Rule 1 evidence gain (#355)."""
    changed: set[str] = _evidence_gain_subjects(canonical, options or [], memory)
    if memory is None:
        return changed
    rows = memory.db.execute(
        "SELECT text FROM facts WHERE kind='subject_state' AND stale=0 ORDER BY coalesce(source_sequence, 0) ASC, id ASC"
    ).fetchall()
    latest: dict[str, str] = {}
    for (txt,) in rows:
        if "|" in str(txt or ""):
            subj = str(txt).split("|", 1)[0]
            latest[subj] = str(txt)
    for subj, recorded in latest.items():
        live = _subject_state_fingerprint(canonical, subj)
        if live is not None and live != recorded:
            changed.add(subj)
    return changed


def _one_record_per_subject(
    menu: list[dict],
    published: set[str],
    *,
    changed_subjects: set[str] | frozenset[str] = frozenset(),
) -> list[dict]:
    """S12 + D-070 + T6/#160: one PUBLISH per subject; permit SUPERSEDE once per subject OR on observed state delta."""
    seen, kept = set(published), []
    for o in menu:
        raw = o.get("raw") or {}
        subject = raw.get("subject_ref")
        if o["action"] == "RECONSTRUCT_PUBLISH" and subject:
            if subject in seen:
                continue
            seen.add(subject)
        elif o["action"] == "RECONSTRUCT" and subject and subject in published:
            continue
        elif o["action"] == "RECONSTRUCT_SUPERSEDE" and subject:
            # D-070 + T6/#160: suppress unchanged revisions, but re-allow when subject state fingerprint changed.
            key = "revised:" + str(subject)
            if key in seen and subject not in changed_subjects:
                continue
            seen.add(key)
        elif o["action"] == "AGREEMENT_FORM":
            # D-072: m01 tried 46 agreements in 200 turns (25 at Cantor), mostly NOT_COLOCATED. One offer per party.
            party = raw.get("player_id") or o.get("target_id")
            key = f"agreement:{party}"
            if key in seen:
                continue
            seen.add(key)
        kept.append(o)
    return kept if len(kept) == len(menu) else [{**o, "i": i} for i, o in enumerate(kept)]


def _starved_for_attention(canonical: dict, verbs: set[str]) -> bool:
    """A role verb is offered here but unaffordable for lack of a budget WAIT restores.

    Engine: WAIT restores attention (+2, cap 8). Below 80 energy it burns 1 unit of material cargo, never an item,
    for +2 energy (cargo.ts:50-63 applyCargoFuel, engine_rules).
    """
    res = canonical.get("resources") or {}
    for aff in canonical.get("affordances") or []:
        if not isinstance(aff, dict) or aff.get("available") is not False:
            continue
        op = str(aff.get("operation") or aff.get("action") or "").upper()
        if op not in verbs:
            continue
        reason = str(aff.get("reason") or "")
        for budget in ("attention", "energy"):
            if budget == "energy" and not _wait_refuels(res):
                continue  # D-033: WAIT at energy 1+ with an empty hold restores nothing
            need = (aff.get("requires") or {}).get(budget)
            have = res.get(budget)
            if isinstance(need, (int, float)) and isinstance(have, (int, float)) and have < need and budget in reason:
                return True
    return False


HARVEST_MAX = 8  # D-032: leaves hold room; cargo MOVE costs +1 regardless of amount
SPEND_READY = 5  # D-050: cargo MOVE 2 + REPAIR 3 (engine COSTS)
# D-052: CONSTRUCT is offered in every room, so routing on it walks to whichever room was seen last.
UBIQUITOUS = frozenset({"CONSTRUCT", "BUILD"})
# D-069: FOCUS is offered in every room; holding it already, m06 WAITed in place 257/385 turns at energy 80.
STAY_EXEMPT = frozenset({"FOCUS", "COMMIT.FOCUS"})
# D-085: the engine refuses these without text, and an affordance never carries any (`message tester "hello"`
# maps to {kind: social}). Only a planner step that wrote grounded text may send one.
TEXT_VERBS = frozenset({"MESSAGE", "SHOUT", "BOARD"})


def _needs_text(action, arguments) -> bool:
    """True when `action` is a social verb and `arguments` carry no text to say (D-085)."""
    if str(action or "").upper() not in TEXT_VERBS:
        return False
    return not str((arguments or {}).get("text") or "").strip()


def _route_verbs(verbs) -> set[str]:
    """Route on the verbs that pick out a room; keep CONSTRUCT only when nothing else is left."""
    v = set(verbs)
    return (v - UBIQUITOUS) or v
SUPPLY_AMOUNT = 3  # D-047: under the engine cap of 5; spreads the vault across peers
LOW_ENERGY = 3  # D-048: a cohort peer at or below this recorded energy with an empty hold gets cargo (WAIT fuel)
LOW_CARGO = 6  # D-048: custodian with fewer than this aboard (cargo_aboard of its free storage) gets cargo


def _can_supply(opt: dict, canonical: dict, *, world_map=None) -> tuple[bool, int]:
    """T3/#157 + #355: verify SUPPLY colocation, actor compute >= 1, active OPERATE_RESOURCE_ACCOUNT office,
    live vault storage, and recipient free_storage >= amount when known."""
    raw = opt.get("raw") or {}
    pid = str(opt.get("target_id") or raw.get("player_id") or "")
    if not pid:
        return False, 0
    res = canonical.get("resources") if isinstance(canonical.get("resources"), dict) else None
    if res is None and isinstance(canonical.get("budgets"), dict):
        res = canonical.get("budgets")
    compute = res.get("compute") if isinstance(res, dict) else None
    if isinstance(compute, (int, float)) and compute < 1:
        return False, 0
    peer_entry = None
    if "players_here" in canonical:
        players_here = [p for p in (canonical.get("players_here") or []) if isinstance(p, dict)]
        peer_entry = next((p for p in players_here if str(p.get("player_id") or "") == pid), None)
        if peer_entry is None:
            return False, 0
    orgs = [o for o in (canonical.get("organizations") or []) if isinstance(o, dict)]
    vault = _vault_storage(canonical) if orgs else SUPPLY_AMOUNT
    if orgs and vault < 1:
        return False, 0
    me = str(canonical.get("self") or "")
    me_handle = me.replace("player.", "", 1)
    if orgs and me:
        all_offices = [
            off
            for o in orgs
            for off in (o.get("offices") or [])
            if isinstance(off, dict)
        ]
        if all_offices:
            holds_res = any(
                str(off.get("authority_profile") or off.get("profile") or "") == "OPERATE_RESOURCE_ACCOUNT"
                and str(off.get("status") or "OCCUPIED") == "OCCUPIED"
                and (str(off.get("holder_id") or "") == me or str(off.get("holder_handle") or "") == me_handle)
                for off in all_offices
            )
            if not holds_res:
                return False, 0
    amount = max(1, min(SUPPLY_AMOUNT, int(vault)))
    if raw.get("resource") in (None, "", "storage"):
        free_storage = None
        if isinstance(peer_entry, dict):
            for candidate in (
                peer_entry.get("free_storage"),
                (peer_entry.get("resources") or {}).get("storage") if isinstance(peer_entry.get("resources"), dict) else None,
                (peer_entry.get("budgets") or {}).get("storage") if isinstance(peer_entry.get("budgets"), dict) else None,
                peer_entry.get("storage"),
            ):
                if isinstance(candidate, (int, float)):
                    free_storage = candidate
                    break
        if free_storage is None and world_map is not None and hasattr(world_map, "position"):
            pos = world_map.position(pid)
            if pos and len(pos) > 2 and isinstance(pos[2], (int, float)):
                free_storage = pos[2]
        if isinstance(free_storage, (int, float)):
            free_int = int(free_storage)
            if free_int < 1:
                return False, 0
            amount = min(amount, free_int)
            if free_int < amount:
                return False, 0
    return True, amount


def _needs_supply(opt: dict, custodian: str | None, world_map, cohort_ids) -> bool:
    """D-048: supply only on recorded need. Positions are each agent's own observation (shared map.db).

    The treasury fills with cargo only (treasury harvest), so cargo is the service. The custodian spends it on
    REPAIR/RESTORE. Any low-energy cohort peer with an empty hold gets it too, because WAIT burns 1 cargo for
    +2 energy (RFC-0119): a peer stuck at energy 0-1 with nothing aboard has no other way back.
    """
    raw = opt.get("raw") or {}
    if raw.get("resource") != "storage":
        return False
    pid = str(opt.get("target_id") or raw.get("player_id") or "")
    pos = world_map.position(pid) if world_map is not None and hasattr(world_map, "position") else None
    free = pos[2] if pos and isinstance(pos[2], (int, float)) else None
    aboard = None if free is None else cargo_aboard(free)
    if custodian and pid.replace("player.", "", 1) == custodian:
        blocked = hasattr(world_map, "work_for") and bool(world_map.work_for(pid, need="materials"))
        return aboard is None or aboard < LOW_CARGO or blocked  # S8: its own work is waiting on materials
    if cohort_ids and pid not in cohort_ids:
        return False
    energy = pos[1] if pos and isinstance(pos[1], (int, float)) else None
    return energy is not None and energy <= LOW_ENERGY and aboard == 0
TREASURY_CAP = 64  # engine TREASURY_STORAGE_CAP (RFC-0133)
TREASURY_BUILD_FLOOR = 12  # D-061: build cost (5-6) + two SUPPLYs (3 each) stay in the vault
BUILD_FUEL_CARGO = 4  # D-063: 4 cargo x WAIT +2 = 8 energy, a generator's holder share


def _treasury_build_waiting(canonical: dict, builds, built=()) -> bool:
    """A treasury build of a role class is offered here and blocked only on the holder's own resources.
    D-094: a class already built is not waited for; `prefer_builds` drops its CONSTRUCT from the menu."""
    want = {b for b in builds if b not in set(built)}
    return any(isinstance(a, dict) and a.get("acting_for") and str(a.get("operation") or "").upper() == "CONSTRUCT"
               and a.get("available") is False and str(a.get("class") or "") in want
               and "treasury" not in str(a.get("reason") or "").lower()
               for a in canonical.get("affordances") or [])


def _vault_storage(canonical: dict) -> int:
    return int(max([(o.get("treasury") or {}).get("storage") or 0 for o in canonical.get("organizations") or []
                    if isinstance(o, dict)] or [0]))


def _toward_needy_custodian(canonical: dict, custodian: str | None, world_map) -> str | None:
    """S7: exit toward the custodian when it is short of cargo (D-048 LOW_CARGO) and the vault can cover a supply."""
    if not custodian or world_map is None or not hasattr(world_map, "position"):
        return None
    vault = max([(o.get("treasury") or {}).get("storage") or 0 for o in canonical.get("organizations") or []
                 if isinstance(o, dict)] or [0])
    if vault < SUPPLY_AMOUNT:
        return None
    pos = world_map.position(f"player.{custodian}")
    blocked = hasattr(world_map, "work_for") and bool(world_map.work_for(f"player.{custodian}", need="materials"))
    if not pos or not isinstance(pos[2], (int, float)) or (cargo_aboard(pos[2]) >= LOW_CARGO and not blocked):
        return None
    loc = canonical.get("location") or {}
    here = loc.get("room_id")
    if not here or pos[0] == here:
        return None
    hop = world_map.next_hop(here, pos[0])
    exits = {e.get("to_room_id"): e.get("direction") for e in loc.get("exits") or [] if isinstance(e, dict)}
    return exits.get(hop) if hop else None


def _vault_harvest_amount(opt: dict, canonical: dict) -> int:
    """Treasury harvest skips the pack, so only node stock and the vault cap bound it."""
    target = opt.get("target_id")
    loc = canonical.get("location") or {}
    stock = next((e.get("stock_amount") for e in (loc.get("entities") or canonical.get("entities") or [])
                  if isinstance(e, dict) and e.get("entity_id") == target), 1)
    org = (opt.get("raw") or {}).get("acting_for")
    vault = next(((o.get("treasury") or {}).get("storage") or 0 for o in canonical.get("organizations") or []
                  if isinstance(o, dict) and o.get("org_id") == org), 0)
    return max(1, int(min(HARVEST_MAX, stock if isinstance(stock, (int, float)) else 1, TREASURY_CAP - vault)))


def _remember_vaults(seen: dict, canonical: dict) -> None:
    """D-091: keep the last treasury storage seen per org; a stripped observation never erases it."""
    for o in canonical.get("organizations") or []:
        if isinstance(o, dict) and o.get("org_id") and isinstance(o.get("treasury"), dict):
            storage = o["treasury"].get("storage")
            if isinstance(storage, (int, float)):
                seen[o["org_id"]] = storage


def _harvest_amount(proposal, canonical: dict, *, max_batch: int = HARVEST_MAX, known_vaults: dict | None = None):
    """HARVEST costs 2 energy flat and WAIT burns 1 cargo for +2 energy, so amount 1 only breaks even.

    Take up to max_batch, bounded by free storage and the node's visible stock.
    D-091: a treasury harvest (`acting_for`) goes to the org vault, not the pack, so the vault headroom bounds
    it, from this observation or else the last level seen. With neither, the planner's amount stands.
    """
    if proposal is None or str(getattr(proposal, "action", "")).upper() != "HARVEST":
        return proposal
    org = (proposal.arguments or {}).get("acting_for")
    if org:
        vault = next(((o.get("treasury") or {}).get("storage") for o in canonical.get("organizations") or []
                      if isinstance(o, dict) and o.get("org_id") == org and isinstance(o.get("treasury"), dict)), None)
        if not isinstance(vault, (int, float)):
            vault = (known_vaults or {}).get(org)
        if isinstance(vault, (int, float)):
            asked = int((proposal.arguments or {}).get("amount") or 1)
            proposal.arguments = {**(proposal.arguments or {}),
                                  "amount": max(1, min(asked, int(TREASURY_CAP - vault)))}
        return proposal
    free = (canonical.get("resources") or {}).get("storage")
    if not isinstance(free, (int, float)) or free < 2:
        return proposal
    target = getattr(proposal, "target_id", None) or (proposal.arguments or {}).get("entity_id")
    loc = canonical.get("location") or {}
    stock = next((e.get("stock_amount") for e in (loc.get("entities") or canonical.get("entities") or [])
                  if isinstance(e, dict) and e.get("entity_id") == target), None)
    if not isinstance(stock, (int, float)):
        return proposal
    amount = int(min(max(1, max_batch), free, stock))
    if amount > 1:
        proposal.arguments = {**(proposal.arguments or {}), "amount": amount}
    return proposal


ATTENTION_VERBS = frozenset({"RECONSTRUCT", "RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE", "ATTEST"})  # engine: attention 2


def _energy_after_move_ok(canonical: dict, explorer: bool) -> bool:
    """S3/S6: walk only when arriving leaves energy for something. Explorers need 2 (arrive at 1, can LOOK and
    still WAIT-rest); m06 spent 38/60 turns at energy <= 1 bouncing MOVE/WAIT. Others keep D-034 (spend the 1)."""
    energy = (canonical.get("resources") or {}).get("energy")
    if not explorer or not isinstance(energy, (int, float)):
        return True
    return energy >= 2


def _role_work(canonical: dict, verbs) -> list[tuple[str, str, str]]:
    """S8/S10: (operation, target, need) for role verbs advertised here, except CONSTRUCT/BUILD (everywhere) and
    depleted nodes. need '' = affordable now."""
    out = []
    for a in canonical.get("affordances") or []:
        if not isinstance(a, dict):
            continue
        op = str(a.get("operation") or a.get("action") or "").upper()
        if op not in verbs or op in ("CONSTRUCT", "BUILD") or not (a.get("available") is not False or _budget_blocked(a)):
            continue
        reason = str(a.get("reason") or "").lower()
        need = ("" if a.get("available") is not False else "materials" if "material" in reason
                else "energy" if "energy" in reason else "attention" if "attention" in reason else "other")
        out.append((op, str(a.get("target_id") or ""), need))
    return out


def _budget_blocked(aff: dict) -> bool:
    """S4: offered but unaffordable for a budget or cargo reason, so the room still has the work.
    "Not enough stock" means the node is depleted: the work is gone."""
    return "stock" not in str(aff.get("reason") or "").lower()


def _with_memory_ref(proposal):
    """D-163: a COMMEMORATE or REMEDIATE with only a target names it in `scar_id`, where the engine reads it.

    Returns a copy; the caller's proposal is unchanged. An explicit `attractor_id` or `scar_id` is kept as it is.
    """
    if proposal is None:
        return proposal
    args = getattr(proposal, "arguments", None) or {}
    verb = str(getattr(proposal, "action", "") or "").upper()
    operation = str(args.get("operation") or "").upper() if isinstance(args, dict) else ""
    target = getattr(proposal, "target_id", None)
    if (verb not in MEMORY_REF_VERBS and operation not in MEMORY_REF_VERBS) or not target or not isinstance(args, dict):
        return proposal
    if args.get("attractor_id") or args.get("scar_id"):
        return proposal
    named = copy.copy(proposal)
    named.arguments = {**args, "scar_id": str(target)}
    return named


def _needs_reentry(canonical: dict) -> bool:
    """True when structured observation fields show this Player is not currently in the world."""
    if canonical.get("in_world") is False:
        return True
    err = canonical.get("error")
    err_code = canonical.get("error_code") or (err.get("code") if isinstance(err, dict) else None)
    return str(err_code or "").upper() == "NOT_IN_WORLD"


ACCESS_DURATION_CYCLES = 4  # D-104: engine pressure.ts; an ACCESS_POLICY restriction lasts this many cycles
RESTRICTED_ROUTE = "that route is restricted"  # D-104: engine MOVE_REJECTED text for an exit under an access DENY


def _move_origin(canonical: dict, proposal) -> tuple[str, str] | None:
    """D-104: (room, direction) a MOVE proposal leaves by, so the next observation can show it was refused."""
    if str(getattr(proposal, "action", "") or "").upper() != "MOVE":
        return None
    loc = canonical.get("location") or {}
    target = getattr(proposal, "target_id", None) or (getattr(proposal, "arguments", None) or {}).get("direction")
    if not target or not loc.get("room_id"):
        return None
    by_room = {e.get("to_room_id"): e.get("direction") for e in loc.get("exits") or [] if isinstance(e, dict)}
    direction = by_room.get(str(target)) or str(target)  # the engine also takes the destination room id
    return str(loc["room_id"]), str(direction)


def _without_exits(canonical: dict, directions: set[str]) -> dict:
    """D-104: a copy of the observation with these exits closed: gone from location.exits, and their MOVE
    affordances marked unavailable. The input is not changed."""
    loc = canonical.get("location") or {}
    exits = [e for e in loc.get("exits") or [] if not (isinstance(e, dict) and e.get("direction") in directions)]
    affordances = [
        {**a, "available": False, "reason": "route restricted"}
        if isinstance(a, dict) and str(a.get("action") or a.get("verb") or "").upper() == "MOVE"
        and (a.get("target_id") or a.get("target") or a.get("direction")) in directions else a
        for a in canonical.get("affordances") or []
    ]
    return {**canonical, "location": {**loc, "exits": exits}, "affordances": affordances}


def _depleted(canonical: dict) -> bool:
    """Energy 0: only WAIT recovers it (engine applyLockoutRest, any hold since #910)."""
    energy = (canonical.get("resources") or {}).get("energy")
    return isinstance(energy, (int, float)) and energy <= 0


def _offered_here(
    canonical: dict,
    verbs: set[str],
    done: set[str] | frozenset = frozenset(),
    *,
    changed_subjects: set[str] | frozenset = frozenset(),
    hidden: set[str] | frozenset = frozenset(),
) -> bool:
    """D-035: the room advertises a role verb even if unaffordable now; stay and rest rather than walk off.
    S4: a depleted node ("Not enough stock") does not count; WAIT cannot fix it.
    D-073: neither does a record of an already-published subject (m04 WAITed 181/600 beside 125 such offers),
    unless Rule 1 evidence gain or state delta unlocked RECONSTRUCT_SUPERSEDE (#355)."""
    for a in canonical.get("affordances") or []:
        if not isinstance(a, dict):
            continue
        op = str(a.get("operation") or a.get("action") or "").upper()
        if op in hidden or op not in verbs or not (a.get("available") is not False or _budget_blocked(a)):
            continue
        subj = a.get("subject_ref")
        if op.startswith("RECONSTRUCT") and subj in done and not (op == "RECONSTRUCT_SUPERSEDE" and subj in changed_subjects):
            continue
        return True
    return False


def _wait_refuels(res: dict) -> bool:
    """Engine: WAIT gives energy at energy < 2 with an empty hold (RFC-0117 amendment 1, Noema#926), at energy 0
    with a full hold (lockout rest), or with cargo aboard (RFC-0119 cargo fuel, cargo.ts:50-63). Not modelled: the
    engine burns material cargo only, never an item, and only while energy is below WAIT_FUEL_BELOW (engine_rules).
    No resident has carried an item (D-160)."""
    energy, storage = res.get("energy"), res.get("storage")
    if not isinstance(energy, (int, float)) or not isinstance(storage, (int, float)):
        return True
    return energy <= 0 or storage < STORAGE_CAPACITY or energy < 2


class CycleWait(NamedTuple):
    """CW-1 (#423): the once-per-cycle WAIT rule's settings."""

    enabled: bool
    after_turns: int
    min_seconds: int


CYCLE_WAIT_ENV = "NOEMA_CYCLE_WAIT"
CYCLE_WAIT_AFTER_TURNS_ENV = "NOEMA_CYCLE_WAIT_AFTER_TURNS"
CYCLE_WAIT_MIN_SECONDS_ENV = "NOEMA_CYCLE_WAIT_MIN_SECONDS"
CYCLE_WAIT_AFTER_TURNS = 3  # turns a resident may take in a cycle before the rule may force its WAIT
CYCLE_WAIT_MIN_SECONDS = 900  # and seconds since it first saw the cycle: a pace floor, not a race (spec #422 R2)
CYCLE_WAIT_MAX_FORCED = 2  # forced WAITs per cycle; past that the cycle is left alone


def _whole_env(env, key: str, default: int, top: int) -> int:
    raw = env.get(key)
    if raw is None:
        return default
    text = str(raw).strip()
    if not (text.isascii() and text.isdigit()) or int(text) > top:
        raise ValueError(f"{key} must be a whole number from 0 to {top}")
    return int(text)


def cycle_wait_config(env) -> CycleWait:
    """CW-1: the rule's settings from the environment. Off unless NOEMA_CYCLE_WAIT=1; a bad value is a startup error."""
    raw = env.get(CYCLE_WAIT_ENV)
    flag = "0" if raw is None else str(raw).strip()
    if flag not in ("0", "1"):
        raise ValueError(f"{CYCLE_WAIT_ENV} must be 0 or 1")
    return CycleWait(
        flag == "1",
        _whole_env(env, CYCLE_WAIT_AFTER_TURNS_ENV, CYCLE_WAIT_AFTER_TURNS, 50),
        _whole_env(env, CYCLE_WAIT_MIN_SECONDS_ENV, CYCLE_WAIT_MIN_SECONDS, 86400),
    )


S4_HOLD_ENV = "NOEMA_S4_HOLD_TURNS"
S4_HOLD_TURNS = 6  # T-1: most S4 WAITs in a row in one room before the repeat guard may walk off. 2 = before T-1.


def s4_hold_turns(env) -> int:
    """T-1: the S4 hold bound from NOEMA_S4_HOLD_TURNS, a whole number of turns. Anything else is a startup error."""
    raw = env.get(S4_HOLD_ENV)
    if raw is None:
        return S4_HOLD_TURNS
    text = str(raw).strip()
    if not (text.isascii() and text.isdigit()):
        raise ValueError(f"{S4_HOLD_ENV} must be a whole number of turns, 0 or more")
    return int(text)


def _s4_held(turn_log: list[dict], room: str) -> int:
    """T-1: how many S4 WAITs in a row this resident has just sent from this room."""
    held = 0
    for turn in reversed(turn_log):
        if not turn.get("s4") or turn.get("room") != room:
            break
        held += 1
    return held


def _least_recent_in_log(rooms: list[str], turn_log: list[dict]) -> str | None:
    """T-1: the room this session has not stood in, or stood in longest ago; ties by room id. No shared state."""
    if not rooms:
        return None
    last = {turn.get("room"): i for i, turn in enumerate(turn_log)}
    return min(rooms, key=lambda r: (last.get(r, -1), r))


def _bump(counts: dict | None, key: str) -> dict:
    """T-4: a per-resident count, kept as a plain dict so the session line can diff it."""
    out = dict(counts or {})
    out[key] = out.get(key, 0) + 1
    return out


def _can_afford_look(canonical: dict) -> bool:
    """Engine actions.ts COSTS.LOOK: attention 1."""
    attention = (canonical.get("resources") or {}).get("attention")
    return not isinstance(attention, (int, float)) or attention >= 1


def _can_afford_move(canonical: dict) -> bool:
    """Engine transport.ts:12-23: MOVE costs 1 energy, +1 while carrying anything (free storage below capacity). A
    route_link or an equipped cargo rig waives the +1; not modelled, so this can only overestimate the cost."""
    res = canonical.get("resources") or {}
    energy, storage = res.get("energy"), res.get("storage")
    if not isinstance(energy, (int, float)):
        return True
    cost = MOVE_BASE_COST + (1 if isinstance(storage, (int, float)) and storage < STORAGE_CAPACITY else 0)
    return energy >= cost


def _hold_ready(canonical: dict, need: int = 6) -> bool:
    """Engine hold = capacity - free storage (cargo_aboard); most builds take 4-6 storage, repair takes 1."""
    storage = (canonical.get("resources") or {}).get("storage")
    return isinstance(storage, (int, float)) and cargo_aboard(storage) >= need


def _hold_empty(canonical: dict) -> bool:
    """Engine: hold occupied = STORAGE_CAPACITY - free storage. Empty hold blocks REPAIR/CONSTRUCT."""
    storage = (canonical.get("resources") or {}).get("storage")
    return isinstance(storage, (int, float)) and storage >= STORAGE_CAPACITY


def _requires_met(aff: dict, resources: dict) -> bool:
    """T3/#157: drop affordances whose explicit budget `requires` exceed current canonical resources."""
    req = aff.get("requires")
    if not isinstance(req, dict) or not isinstance(resources, dict) or not resources:
        return True
    for budget in ("energy", "attention", "compute", "storage"):
        need = req.get(budget)
        have = resources.get(budget)
        if isinstance(need, (int, float)) and isinstance(have, (int, float)) and have < need:
            return False
    return True


OPTIONS_SAFETY_CAP = 256  # D-106: bounds a pathological observation only; the most seen after the role filter is 148


def _options(canonical: dict, allowed: frozenset) -> list[dict]:
    """Available advertised affordances this role may use, as an indexed list.

    `action` is the operation the server executes (ORG_INVITE -> ORG_MEMBER_ADD) and
    `raw` is kept so the proposal is built by the client's own affordance mapper.

    D-106: no 40-entry cap here any more. Capped in observation order, the per-Player TRADE, SUPPLY and
    ORG_MEMBER_ADD entries of a crowded Civic Exchange filled the 40 and cut CONVERT (m02) and AGREEMENT_FORM (m01)
    for the planner, the role fallback and the D-100 and D-102 lookups. The model's own menu is still capped at 24
    entries in `_ask`, after the planner-only verbs are hidden.

    D-160: REFINE and CONVERT follow the engine's `available` like every other verb. Since Noema #990 it checks the
    reconciled lots and the hold, so the adapter's own copies of those checks (D-100, D-102, D-109) are retired.
    """
    resources = canonical.get("resources") if isinstance(canonical.get("resources"), dict) else {}
    out = []
    for aff in canonical.get("affordances") or []:
        if not isinstance(aff, dict) or aff.get("available") is False:
            continue
        if not _requires_met(aff, resources):
            continue
        shown = str(aff.get("action") or aff.get("verb") or "").upper()
        op = str(aff.get("operation") or shown).upper()
        if allowed and op not in allowed and shown not in allowed:
            continue
        if "ORG_OFFICE_ACT" in (shown, op):
            # #1040: only the existing notice shape is eligible. An ambiguous
            # row must not fall through to the SDK's generic proposal mapper.
            cmd = str(aff.get("cmd") or "").split(None, 1)
            notice = aff.get("authority_profile") == "PUBLISH_NOTICE" or cmd[:1] == ["notice"]
            if not notice or "governance_rule" in aff or "rule_decision" in aff:
                continue
        out.append({"i": len(out), "action": shown if shown in allowed else op, "label": str(aff.get("label") or "")[:60],
                    "target_id": aff.get("target_id") or aff.get("target"), "target_label": aff.get("target_label"),
                    "arguments": {k: aff[k] for k in ("org_id", "office_id") if k in aff}, "raw": aff})
        if len(out) >= OPTIONS_SAFETY_CAP:
            break
    return _deepest_harvests(out, canonical)


def _harvest_bucket(entity: dict):
    """Grade class a hold harvest of this node would get (engine lots.ts:77-82 harvestGrade: a missing condition
    counts as 100, below HARVEST_WORN_BELOW is WORN, HARVEST_REFINED_AT or more can be REFINED with a plasma cutter,
    else SOUND). None if unreadable."""
    cond = entity.get("condition")
    cond = 100 if cond is None else cond
    if not isinstance(cond, (int, float)) or isinstance(cond, bool):
        return None
    return "WORN" if cond < HARVEST_WORN_BELOW else ("FINE" if cond >= HARVEST_REFINED_AT else "SOUND")


def _deepest_harvests(options: list[dict], canonical: dict) -> list[dict]:
    """D-113: of equivalent pack HARVESTs, keep only the deepest node.

    A hold harvest credits a lot of the room's archetype at a grade set by the node's condition, for energy 2 and
    compute 1 whichever node it names, and is refused "There is not enough left to take that much." when the node holds
    less than the amount. So nodes with the same stock_resource and grade class differ only in stock. At Civic
    Exchange the Exchange Fabricator (max_stock 9, observed mean 2.24) sat beside a salvage cache holding thousands:
    accepted harvests that named the Fabricator took a mean of 1.47 units where the cache would have given 2.23, and
    47 were refused "not enough left"; the cache drew none. Treasury harvests (acting_for), nodes with no visible stock
    and unreadable grades are left alone, and only offered harvests compete, so a menu with a HARVEST keeps one.
    """
    loc = canonical.get("location") or {}
    ents = {e.get("entity_id"): e for e in (loc.get("entities") or canonical.get("entities") or []) if isinstance(e, dict)}
    best: dict[tuple, object] = {}
    keyed: dict[int, tuple] = {}
    for n, opt in enumerate(options):
        raw = opt.get("raw") or {}
        if str(raw.get("operation") or raw.get("action") or "").upper() != "HARVEST" or raw.get("acting_for"):
            continue
        ent = ents.get(opt.get("target_id"))
        stock = ent.get("stock_amount") if isinstance(ent, dict) else None
        if not isinstance(stock, (int, float)) or isinstance(stock, bool) or not ent.get("stock_resource"):
            continue
        bucket = _harvest_bucket(ent)
        if bucket is None:
            continue
        key = (ent.get("stock_resource"), bucket)
        keyed[n] = key
        if key not in best or stock > ents[best[key]]["stock_amount"]:
            best[key] = opt.get("target_id")
    kept = [o for n, o in enumerate(options) if n not in keyed or o.get("target_id") == best[keyed[n]]]
    return options if len(kept) == len(options) else [{**o, "i": i} for i, o in enumerate(kept)]


def _proposal(opt: dict, default_args: dict, memory=None, *, world_map=None, canonical: dict | None = None):
    from noema_client.affordances import proposal_from_affordance
    from noema_client.types import ActionProposal

    base = proposal_from_affordance(opt["raw"]) if opt.get("raw") else None
    if base is None:
        return ActionProposal(action=opt["action"], target_id=opt.get("target_id"), arguments=dict(default_args.get(opt["action"], {})))
    args = {**default_args.get(base.action, {}), **_cmd_args(opt["raw"]), **dict(base.arguments or {})}
    if base.action == "SUPPLY":
        args.setdefault("amount", SUPPLY_AMOUNT)  # engine requires 1..5; model-picked SUPPLY carried none
    if base.action == "ORG_OFFICE_ACT":
        if not args.get("org_id"):
            return None  # T3/#157: ORG_OFFICE_ACT without org_id fails INVALID_REQUEST
        if not args.get("notice") and not args.get("governance_rule"):
            notice = grounded_notice(memory, world_map=world_map, canonical=canonical)
            if not notice:
                return None  # nothing observed worth publishing; never post filler (S13)
            args["notice"] = notice
    return ActionProposal(action=base.action, target_id=base.target_id, arguments=args)


def _cmd_args(raw: dict) -> dict:
    """Fallback argument extraction for legacy ORG_* affordances missing structured SDK fields.

    `noema-client 0.3.2` natively forwards `convert_mode`, `swap_id`, `residue_id`, `agent_id`,
    `display_name`, `name`, `profile`, `role`, `governance_rule`, and `rule_decision`. Only
    derive omitted legacy `ORG_*` fields when absent from `raw`.
    """
    import shlex

    op = str(raw.get("operation") or raw.get("action") or "").upper()
    if not op.startswith("ORG_"):
        return {}
    out: dict = {}
    parts: list[str] | None = None

    def _parts() -> list[str]:
        nonlocal parts
        if parts is None:
            try:
                parts = shlex.split(str(raw.get("cmd") or ""))
            except ValueError:
                parts = []
        return parts

    if not raw.get("org_id") or not raw.get("office_id"):
        for ref in [raw.get("target_id")] + _parts():
            ref = str(ref or "")
            if ref.startswith("org.") and not raw.get("org_id") and "org_id" not in out:
                out["org_id"] = ref
            elif ref.startswith("office."):
                if not raw.get("office_id") and "office_id" not in out:
                    out["office_id"] = ref
                if not raw.get("org_id") and "org_id" not in out and ref.count(".") >= 3:
                    out["org_id"] = f"org.{ref.split('.')[1]}.{ref.split('.')[2]}"
    if op in AGENT_OPS and not raw.get("agent_id"):
        label = raw.get("player_id") or raw.get("target_label")
        if label:
            out["agent_id"] = label if str(label).startswith("player.") else f"player.{label}"
    need_kv = [k for k, field in (("name", "display_name"), ("profile", "profile"), ("role", "role")) if not raw.get(field)]
    if "name" in need_kv and raw.get("name"):
        need_kv.remove("name")
    if need_kv:
        kv = dict(p.split("=", 1) for p in _parts() if "=" in p)
        for key in need_kv:
            if key in kv:
                out["display_name" if key == "name" else key] = kv[key]
    return {k: v for k, v in out.items() if v}


def grounded_market_and_contract_digest(
    memory,
    world_map,
    canonical: dict | None = None,
    org_name: str = "Reach Compact",
) -> str | None:
    """Grounded TRADE_NOTICE / BOARD digest of active barter_stall stock and open WS06 contracts (RFC-0141 §2.2, T6/#160)."""
    if memory is None or world_map is None or not hasattr(world_map, "observed_listings"):
        return None
    listings = [l for l in world_map.observed_listings() if int(l.get("fills_remaining") or 0) > 0]
    contracts = [c for c in ((canonical or {}).get("open_contracts") or []) if isinstance(c, dict)]
    if not listings and not contracts:
        return None
    seq_candidates = [int(l.get("seen_seq") or 0) for l in listings]
    if canonical and isinstance(canonical.get("sequence"), int) and not seq_candidates:
        seq_candidates.append(int(canonical["sequence"]))
    obs_seq = max(seq_candidates) if seq_candidates else 0
    parts: list[str] = []
    if listings:
        summaries = []
        for l in listings[:3]:
            kind = str(l.get("listing_kind") or "OFFER")
            offer_s = str(l.get("offer_json") or "")
            ask_s = str(l.get("ask_json") or "")
            item_tag = ""
            for token in ("power_cell", "chrono_lens", "arc_welder", "plasma_cutter", "signal_transceiver", "FERROUS_ORE", "SALVAGE_COMPOSITE", "SILICA_CELL"):
                if token in offer_s or token in ask_s:
                    item_tag = f"({token})"
                    break
            summaries.append(f"{kind}{item_tag}")
        # D-096: name the room the stall stands in (the Compact's is in the Archive, D-092); "Exchange stall" sent
        # readers to Civic Exchange, where none stands. Group by room; fall back to the room id when no name is known.
        rooms: list[str] = []
        for l in listings[:3]:
            rid = str(l.get("room_id") or "")
            if rid and rid not in rooms:
                rooms.append(rid)
        names = []
        for rid in rooms:
            row = world_map.db.execute("SELECT name FROM rooms WHERE room_id=?", (rid,)).fetchone() if hasattr(world_map, "db") else None
            names.append((row[0] if row and row[0] else rid))
        where = " / ".join(names) if names else "Market"
        parts.append(f"{where} stall: " + ", ".join(summaries))
    if contracts:
        c_summaries = []
        for c in contracts[:2]:
            ck = str(c.get("kind") or "CONTRACT")
            detail = c.get("target_item_archetype") or c.get("target_material") or ""
            c_summaries.append(f"{ck}({detail})" if detail else ck)
        parts.append("Open contracts: " + ", ".join(c_summaries))
    core = "; ".join(parts)
    dedup_key = f"trade_digest:{core}|seq={obs_seq}"
    text = f"{org_name} TRADE_NOTICE: {core} (observed at seq {obs_seq})"[:280]
    from .outcome_memory import communication_key

    posted = {t for (t,) in memory.db.execute("SELECT text FROM facts WHERE kind='noticed'").fetchall()}
    if dedup_key in posted or communication_key(text) in posted:
        return None
    return text


def grounded_notice(
    memory,
    org_name: str = "the Compact",
    *,
    world_map=None,
    canonical: dict | None = None,
) -> str | None:
    """A public notice built only from observed, non-stale facts, citing the source sequence (S13, T6/#160).

    D-059: skip the speaker's own echoes ("Notice posted", "You wait", "You arrive"): m05 was publishing its last
    consequence, which was usually its previous notice. One notice per fact (kind `noticed`)."""
    if memory is None:
        return None
    if world_map is not None:
        digest_notice = grounded_market_and_contract_digest(memory, world_map, canonical, org_name=org_name)
        if digest_notice:
            return digest_notice
    posted = {t for (t,) in memory.db.execute("SELECT text FROM facts WHERE kind='noticed'").fetchall()}
    rows = memory.db.execute(
        "SELECT text, source_sequence FROM facts WHERE stale=0 AND kind IN ('consequence','room') "
        "AND text NOT LIKE 'You %' AND text NOT LIKE 'Enter the world%' AND text NOT LIKE 'Notice posted%' "
        "AND text NOT LIKE 'Reconstruction published%' AND text NOT LIKE 'Welcome to%' "
        "AND text NOT LIKE '%Open ground%' "
        "ORDER BY sequence DESC LIMIT 12").fetchall()
    from .outcome_memory import communication_key

    row = next((r for r in rows if r[0] not in posted and communication_key(
        f"{org_name} notice: {r[0]} (observed at seq {r[1]})"[:280]) not in posted), None)
    if not row:
        return None
    text, seq = row
    return f"{org_name} notice: {text} (observed at seq {seq})"[:280]


AGENT_OPS = {"ORG_MEMBER_ADD", "ORG_OFFICE_ASSIGN", "ORG_SUCCESSION_DESIGNATE", "ORG_SUCCESSION_CONSENT"}


def _compact(canonical):
    """Keep only decision-relevant LOOK fields so a 3B model fits its window."""
    keep = ("room", "room_id", "room_name", "affordances", "available_actions", "exits", "entities", "resources", "cargo", "budget", "energy", "world_status")
    out = {k: canonical[k] for k in keep if k in canonical}
    return out or canonical


def reflect(
    adapter: OrinAdapter,
    persona: dict,
    recent: list[dict],
    *,
    dossier: dict | None = None,
    knobs: dict | None = None,
) -> object:
    """Ask the model for a grounded, bounded persona + tactical knob patch from this session's dossier."""
    from .rsi import role_knobs

    shown = role_knobs(persona.get("role"))  # D-111: only the knobs this role's code reads
    system = (
        "You reflect on a NOEMA character's last session dossier and propose small, evidence-grounded improvements. "
        "Reply ONLY with JSON {\"trait_deltas\": {trait: number between -0.1 and 0.1}, "
        "\"knob_deltas\": {optional, knob: change}, \"lesson\": one short sentence citing an observed fact, "
        "\"lesson_seq\": integer sequence from valid_sequences, \"quirk\": optional new quirk}. "
        "Traits: caution, curiosity, sociability, thrift. "
        f"Knobs: {', '.join(shown)}. current_knobs gives each knob's value, min, max and max_step. A knob moves at most "
        "max_step per reflection: integer knobs move by whole steps (1 or -1), and a change past min or max does "
        "nothing. Do not change name or role."
    )
    user = _reflect_user(persona, recent, dossier, None if knobs is None else {k: v for k, v in knobs.items()
                                                                              if k in shown})
    cloud = None if getattr(adapter, "independent_mode", False) else _cloud_reflect(system, user)
    if cloud is not None:
        return _reflection_route(adapter, "cloud", cloud)
    if os.environ.get("NOEMA_REFLECT_LOCAL_FALLBACK", "0") != "1":
        return _reflection_route(adapter, "no_cloud", None)  # skip rather than load the Orin's model (D-015)
    if getattr(adapter, "inference_scheduler", None) is None:
        # R5 (T-5): the board reflects only in the scheduler's `reflection` class, which starts only on green
        # admission and never ahead of a queued turn. Without the scheduler neither holds, so this session is skipped.
        return _reflection_route(adapter, "local_unscheduled", None)
    from .inference_scheduler import SchedulerAbstain

    try:
        with inference_class_scope(adapter, "reflection"):
            out = adapter._chat(system, user, num_predict=240)
    except SchedulerAbstain:
        return _reflection_route(adapter, "local_abstain", None)  # not green in time, or queued past its deadline
    except Exception:
        return _reflection_route(adapter, "local_error", None)
    return _reflection_route(adapter, "local" if out else "local_empty", out)


def _reflection_route(adapter, route: str, result):
    """Record how this session's reflection went (T-5), for the session line's `reflection_route`."""
    try:
        adapter.last_reflection_route = route
    except Exception:
        pass
    return result


# The private Worker passes at most this much of the reflect user message to the model (cloud/memory-sync,
# `body.user.slice(0, 6000)`).
REFLECT_USER_LIMIT = 6000
REFLECT_LESSONS = 5  # the window prompt_block() gives the decide prompt


def _reflect_user(persona: dict, recent: list[dict], dossier: dict | None, knobs: dict | None) -> str:
    """The reflect request as complete JSON within the Worker's limit (D-105).

    It used to be `json.dumps(payload, sort_keys=True)[:6000]`. Sorted keys put the persona after the 4 to 5 KB
    dossier, so on a full session the cut fell inside the persona's lessons: the model never saw the character's
    traits, name, role or quirk, nor session_actions, and the JSON ended mid-string. Now the persona comes first with
    its last 5 lessons, and each knob carries its bounds and step. If the text is still too long, session_actions goes
    first (the dossier's recent turns cover the same turns in more detail), then the oldest recent turns.
    """
    from .rsi import KNOB_SPECS, knob_max_step

    payload: dict = {"persona": {
        "name": persona.get("name"), "role": persona.get("role"), "traits": persona.get("traits"),
        "quirk": persona.get("quirk"), "lessons": list(persona.get("lessons") or [])[-REFLECT_LESSONS:],
    }}
    if knobs is not None:
        payload["current_knobs"] = {
            k: {"value": v} if k not in KNOB_SPECS else
            {"value": v, "min": KNOB_SPECS[k][1], "max": KNOB_SPECS[k][2], "max_step": knob_max_step(KNOB_SPECS[k][3])}
            for k, v in knobs.items()}
    if dossier is not None:
        payload["dossier"] = {**dossier, "recent_turns": list(dossier.get("recent_turns") or [])}
    payload["session_actions"] = list((recent or [])[-40:])

    def dump() -> str:
        return json.dumps(payload, default=str)

    out = dump()
    if len(out) > REFLECT_USER_LIMIT:
        payload.pop("session_actions")
        out = dump()
    turns = (payload.get("dossier") or {}).get("recent_turns") or []
    while len(out) > REFLECT_USER_LIMIT and turns:
        turns.pop(0)
        out = dump()
    lessons = payload["persona"]["lessons"]
    while len(out) > REFLECT_USER_LIMIT and lessons:
        lessons.pop(0)
        out = dump()
    return out


def _cloud_reflect(system: str, user: str) -> dict | None:
    """Reflection on Workers AI via the private memory Worker (D-015). None when unset or unreachable.

    D-103: asks for no thinking. With thinking on, gemma-4's reasoning used all 1024 tokens on a full dossier and
    returned no answer, so no reflection was accepted from 11-26 to 11-29.
    """
    return _cloud_call("/reflect", system, user, timeout=60, thinking=False)


def _cloud_call(path: str, system: str, user: str, *, max_tokens: int | None = None, timeout: float = 60,
                tier: str | None = None, thinking: bool | None = None) -> dict | None:
    """POST to the private Worker; parse the first JSON object from the model text."""
    if os.environ.get("NOEMA_INDEPENDENT_MODE") == "1":
        return None
    url, token = os.environ.get("MEMORY_SYNC_URL"), os.environ.get("MEMORY_SYNC_TOKEN")
    if not url or not token:
        return None
    body = {"system": system, "user": user}
    if max_tokens:
        body["max_tokens"] = max_tokens
    if tier:
        body["tier"] = tier
    if thinking is not None:
        body["thinking"] = thinking
    req = urllib.request.Request(url.rstrip("/") + path, method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"authorization": f"Bearer {token}", "content-type": "application/json",
                                          "user-agent": "noema-orin/1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = str(json.loads(resp.read().decode()).get("text") or "")
    except Exception:
        return None
    try:
        data = json.loads(text[text.find("{"): text.rfind("}") + 1] or "{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) and data else None


def from_env(brief: str) -> OrinAdapter:
    # D-090: llama-server (:8081, OpenAI route) is the only local runtime; Ollama is retired.
    return OrinAdapter(base_url=os.environ.get("NOEMA_LLM_BASE", "http://127.0.0.1:8081/v1"),
                       model=os.environ.get("NOEMA_LLM_MODEL", "qwen2.5-3b"), brief=brief)
