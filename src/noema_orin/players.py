"""Persistent civic Player loop for one Orin member (D-009).

Needs the official ``noema-client`` (Python >=3.11) and an approved credential in the
member's own config dir. Runs bounded ``play`` sessions back to back until SIGTERM, which ends the
current session at the next turn boundary (D-099). Decisions come from an OpenAI-compatible endpoint
(the local llama-server by default, D-090).
"""

import argparse
import contextlib
import http.client
import json
import os
import signal
import stat
import sys
import time
from pathlib import Path

from .reason_codes import VERSION as REASON_CODES_VERSION
from .roles import DENY_ALWAYS, deny_list, role_for
from .telemetry import rejection_summary, stop_detail, world_refused_all

# D-101: stop reasons that say the world stopped the session. Neither sample the RSI ratchet nor ask for a reflection.
WORLD_STOPS = frozenset({"world_incident", "world_paused"})
WORLD_STOP_CODES = frozenset({"WORLD_INCIDENT", "WORLD_PAUSED"})


def world_stop_met(rejections) -> bool:
    """D-107: whether any of the session's refusals was a world stop (`VERB:WORLD_INCIDENT` or `VERB:WORLD_PAUSED`).

    D-101 left such a session unscored only when it also ended on the world stop. The client's LOOK can find the
    world ACTIVE again (or the breaker trips first), and the session then ends `duration_elapsed` or
    `circuit_breaker`: 61 of those were scored live, and m02's had a median fitness of 0.1458 against 0.4125 clean.
    """
    by_code = rejections.get("by_verb_code") if isinstance(rejections, dict) else None
    if not isinstance(by_code, dict):
        return False
    return any(str(k).rsplit(":", 1)[-1].upper() in WORLD_STOP_CODES and isinstance(v, (int, float)) and v > 0
               for k, v in by_code.items())


def reason_counts(now: dict | None, at_start: dict) -> dict:
    """T-4: this session's non-zero turn-choice counts, by reason code or by rejection rule. Aggregates only (R8)."""
    diff = {k: int(v) - int(at_start.get(k, 0)) for k, v in (now or {}).items()}
    return {k: diff[k] for k in sorted(diff) if diff[k]}


def session_decisions(now: dict, at_start: dict) -> dict:
    """D-110: this session's decisions by source, from the adapter's running counts now and at the session's start.

    `adapter.stats` lives for the whole process, so the session line used to carry the running total: m04's process
    from log line 8889 printed sums of 37, 76, 110 and 140 for sessions of 31, 31, 27 and 24 turns.
    """
    return {k: int(v) - int(at_start.get(k, 0)) for k, v in now.items()}


def _wait_outbox(home: Path | None) -> str | None:
    """Only the SDK creates and updates the journal. Refuse to bypass existing state."""
    setting = os.environ.get("NOEMA_WAIT_OUTBOX", "0")
    if setting not in ("0", "1"):
        raise ValueError("NOEMA_WAIT_OUTBOX must be 0 or 1")
    leaf = home / "wait-outbox" if home is not None else None
    try:
        existing = leaf.lstat() if leaf is not None else None
    except FileNotFoundError:
        existing = None
    if setting == "0":
        if existing is not None:
            raise RuntimeError("existing wait-outbox requires recovery or explicit offline retirement")
        return None
    if os.environ.get("NOEMA_GUARD_WAIT") != "1":
        raise ValueError("NOEMA_WAIT_OUTBOX requires NOEMA_GUARD_WAIT=1")
    if os.name != "posix" or not callable(getattr(os, "getuid", None)):
        raise RuntimeError("NOEMA_WAIT_OUTBOX requires POSIX directory ownership and locking")
    if home is None or not home.is_absolute() or home.resolve() != home:
        raise ValueError("wait-outbox requires a canonical absolute player home")
    try:
        parent = home.lstat()
    except FileNotFoundError:
        raise ValueError("wait-outbox requires an existing player home") from None
    for entry in (parent, existing):
        if entry is not None and (not stat.S_ISDIR(entry.st_mode) or entry.st_uid != os.getuid()
                                   or stat.S_IMODE(entry.st_mode) != 0o700):
            raise ValueError("player home and wait-outbox must be private owned directories (0700)")
    return str(leaf)


def _client_policy(config_home: Path | None, **options):
    """Require SDK support when guarded voting is requested. Leave older clients alone by default."""
    from noema_client.policy import ClientPolicy

    outbox = _wait_outbox(config_home)
    setting = os.environ.get("NOEMA_GUARD_WAIT", "0")
    if setting == "0":
        return ClientPolicy(**options)
    if setting != "1":
        raise ValueError("NOEMA_GUARD_WAIT must be 0 or 1")
    error = "NOEMA_GUARD_WAIT requires noema-client with guard_wait support"
    if outbox is not None:
        options["wait_outbox"] = outbox
        error += " and wait_outbox support"
    try:
        policy = ClientPolicy(guard_wait=True, **options)
    except TypeError as exc:
        raise RuntimeError(error) from exc
    if getattr(policy, "guard_wait", None) is not True:
        raise RuntimeError(error)
    if outbox is not None:
        if getattr(policy, "wait_outbox", None) != outbox:
            raise RuntimeError(error)
        from noema_client.runner import Runner

        if not callable(getattr(Runner, "recover_wait", None)):
            raise RuntimeError("NOEMA_WAIT_OUTBOX requires SDK Runner.recover_wait")
    return policy


def _player_client(factory, home, policy):
    if getattr(policy, "wait_outbox", None) is not None:
        return factory(config_home=home, policy=policy, transport="http")
    return factory(config_home=home, policy=policy)


def _outbox_status(report):
    detail = getattr(report, "detail", None)
    reason = getattr(report[-1], "reason", None) if report else None
    for status in ("WAIT_OUTBOX_BLOCKED", "WAIT_OUTBOX_RECOVERED", "WAIT_OUTBOX_CURRENT"):
        if status in (reason, detail):
            return status
    return None


def build_policy(role: str, *, independent_mode: bool = False, config_home: Path | None = None):
    spec = role_for(role, independent_mode=independent_mode)
    if spec.get("operator"):
        return _client_policy(
            config_home,
            allow_trade=False,
            allow_trade_p2p=False,
            allow_shop_fulfill=False,
            allow_shop_manage=False,
            allow_agreement=False,
            allow_access=False,
            allow_contest=False,
            allow_contest_declare=False,
            allow_contest_defend=False,
            allow_items=False,
            allowed_actions=list(spec["allow"]),
            denied_actions=list(deny_list(independent_mode=False)) + ["TRADE", "CONTEST_DEFEND"],
            max_consecutive_failures=3,
        )
    if independent_mode:
        return _client_policy(
            config_home,
            allow_trade=True,
            allow_trade_p2p=True,
            allow_shop_fulfill=True,
            allow_shop_manage=(role == "quartermaster"),
            allow_agreement=True,
            allow_access=False,
            allow_contest=True,
            allow_contest_declare=True,
            allow_contest_defend=True,
            allow_items=True,
            allowed_actions=list(spec["allow"]),
            denied_actions=list(deny_list(independent_mode=True)),
            max_consecutive_failures=3,
        )
    return _client_policy(
        config_home,
        allow_trade=False,
        allow_trade_p2p=False,
        allow_shop_fulfill=True,
        allow_shop_manage=(role == "quartermaster"),
        allow_agreement=True,
        allow_access=False,
        allow_contest=False,
        allow_contest_declare=False,
        allow_contest_defend=(role in ("surveyor", "archivist", "founder", "custodian")),
        allow_items=True,
        allowed_actions=list(spec["allow"]),
        denied_actions=list(DENY_ALWAYS),
        max_consecutive_failures=3,
    )


def member_phase_jitter(member: str, turn_gap: float) -> float:
    """Deterministic sub-gap phase jitter (T3/#157) to desynchronize 6 agents off cycle-head boundaries."""
    import hashlib

    digest = hashlib.sha256(str(member).encode("utf-8")).digest()
    frac = int.from_bytes(digest[:2], "big") / 65535.0
    span = max(0.5, min(3.5, float(turn_gap) * 0.35))
    return round(0.3 + frac * span, 1)


def stagger(
    members: list[str],
    member: str,
    cooldown: float,
    turn_gap: float,
    *,
    jitter_s: float = 0.0,
) -> tuple[float, float]:
    """Spread one shared model across the cohort: cooldown grows with cohort size, starts are offset."""
    n = max(1, len(members))
    cool = max(cooldown, turn_gap * n)
    idx = members.index(member) if member in members else 0
    return cool, round(idx * cool / n + float(jitter_s), 1)


def cohort_ids(root: Path) -> set[str]:
    """Player ids the Orin agents have observed for themselves (shared/cohort.tsv)."""
    path = root / "shared" / "cohort.tsv"
    if not path.exists():
        return set()
    return {line.split("\t")[1] for line in path.read_text().splitlines() if "\t" in line}


def role_handles(root: Path, roles: dict[str, str]) -> dict[str, str]:
    """role -> engine handle, from roles.tsv (member->role) and shared/cohort.tsv (member->player id)."""
    path = root / "shared" / "cohort.tsv"
    if not path.exists():
        return {}
    ids = dict(line.split("\t", 1) for line in path.read_text().splitlines() if "\t" in line)
    return {roles[m]: pid.strip().replace("player.", "", 1) for m, pid in ids.items() if m in roles}


def record_self(root: Path, member: str, player_id: str | None) -> None:
    if not player_id:
        return
    import fcntl
    from .rsi import atomic_write_text

    path = root / "shared" / "cohort.tsv"
    lock_path = root / "shared" / ".cohort.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            rows = dict(line.split("\t", 1) for line in path.read_text().splitlines() if "\t" in line) if path.exists() else {}
            if rows.get(member) != player_id:
                rows[member] = player_id
                atomic_write_text(path, "".join(f"{k}\t{v}\n" for k, v in sorted(rows.items())), mode=0o644)
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


class StopFlag:
    """The unit's stop signal, set from the SIGTERM handler (D-099).

    Not a threading.Event. Event.set() takes the Event's lock, which Event.wait() also holds for a moment on its way
    in and out, so a SIGTERM handled in that moment deadlocks the main thread until systemd's SIGKILL. Python also
    runs handlers only on the main thread, so a signal the kernel gives another thread (the websockets keepalive)
    is handled when the main thread next wakes, which in Event.wait(56) can be 56 s later. set() here is one
    assignment, and wait() sleeps in slices of `poll` seconds, so a stop is seen within `poll` seconds whichever
    thread took the signal.
    """

    def __init__(self, poll: float = 0.25) -> None:
        self._flag = False
        self.poll = poll

    def set(self) -> None:
        self._flag = True

    def is_set(self) -> bool:
        return self._flag

    def wait(self, timeout: float | None = None) -> bool:
        end = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        while not self._flag:
            left = self.poll if end is None else min(self.poll, end - time.monotonic())
            if left <= 0:
                break
            time.sleep(left)
        return self._flag


def _is_retryable_ws(exc: BaseException) -> bool:
    try:
        from noema_client.errors import NoemaTransportError
        from noema_client.protocol import is_retryable_ws_error
    except ImportError:
        return "ConnectionClosed" in type(exc).__name__
    return isinstance(exc, NoemaTransportError) or is_retryable_ws_error(exc)


def _is_transport_drop(exc: BaseException) -> bool:
    """True for a network fault, which ends the session; the loop reconnects (D-164).

    `http.client.HTTPException` covers a response cut off mid-body (`IncompleteRead`), which is
    not an `OSError`. noema-client 0.3.7's `send_command` retries only `OSError`-family faults, so
    an `IncompleteRead` reaches `play()`'s caller. Anything else is a bug and still raises.
    """
    if isinstance(exc, (ConnectionError, EOFError, OSError, http.client.HTTPException)):
        return True
    return _is_retryable_ws(exc)


class PacedAdapter:
    """Stop-aware adapter wrapper and local abstention report normalizer.

    `noema-client 0.3.2`'s `play(..., stop_event=stop)` natively sleeps on `stop_event` between turns;
    `decide()` stays non-blocking and guards against starting a turn after `stop` is set.
    """

    def __init__(self, inner, stop, pause: float = 0.0, *, duration: float | None = None, clock=None) -> None:
        self.inner = inner
        self.stop = stop
        self.pause = max(0.0, float(pause))
        self.duration = duration
        self.clock = clock or time.monotonic
        self.begin()

    def begin(self) -> None:
        """Start a session. Call right before each client.play()."""
        self.decided = 0
        self.started = self.clock()
        self.declined: str | None = None

    def decide(self, context):
        if self.stop.is_set():
            self.declined = "stop"
            return None
        self.decided += 1
        proposal = self.inner.decide(context)
        if proposal is None and getattr(self.inner, "outcome_capacity_declined", False) is True:
            self.declined = "outcome_journal_capacity"
        return proposal

    def settle(self, report):
        """Remove an unsent local stop from action totals and preserve its stop reason."""
        from noema_client.types import StopReason

        stop_reason = getattr(report, "stop_reason", None)
        if stop_reason == StopReason.USER_INTERRUPT and getattr(report, "detail", None) is None and (
            self.declined == "stop" or self.stop.is_set()
        ):
            report.detail = "SIGTERM"
            return report
        if self.declined is None or stop_reason != StopReason.NO_PROPOSAL:
            return report
        last = report[-1] if len(report) else None
        if last is not None and getattr(last, "proposal", "") is None and getattr(last, "reason", None) == "no_proposal":
            report.pop()
            report.attempted = max(0, report.attempted - 1)
            report.rejected = max(0, report.rejected - 1)
        if self.declined == "stop":
            report.stop_reason, report.detail = StopReason.USER_INTERRUPT, "SIGTERM"
        return report


@contextlib.contextmanager
def _independent_env(enabled: bool):
    if not enabled:
        yield
        return
    saved = {k: os.environ.get(k) for k in ("MEMORY_SYNC_URL", "MEMORY_SYNC_TOKEN", "NOEMA_INDEPENDENT_MODE")}
    os.environ.pop("MEMORY_SYNC_URL", None)
    os.environ.pop("MEMORY_SYNC_TOKEN", None)
    os.environ["NOEMA_INDEPENDENT_MODE"] = "1"
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Persistent Orin civic Player")
    ap.add_argument("--member", required=True)
    ap.add_argument("--root", type=Path, default=Path.home() / "noema-players")
    ap.add_argument("--session-seconds", type=float, default=1800)
    ap.add_argument("--cooldown", type=float, default=20)
    ap.add_argument("--turn-gap", type=float, default=8, help="seconds of model time reserved per cohort member (T19)")
    ap.add_argument("--agency-phase2", action="store_true", help="source-only Phase II preflight, currently blocked by the authenticated scope client contract")
    ap.add_argument("--independent-mode", action="store_true", help="enforce PSR-1:66 per-resident isolation: disable shared map/cohort/leases/memory_sync and lift legacy interactive verb bans")
    ns = ap.parse_args(argv)
    if ns.agency_phase2:
        # SDK observe() can auto-ENTER and exposes no authenticated genesis.
        # Do not initialize credentials, adapters or legacy cognition as a probe.
        print(json.dumps({"status": "AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED", "claim_label": "NOT_COMPUTABLE"}), flush=True)
        return 4
    roles = dict(line.split("\t") for line in (ns.root / "roles.tsv").read_text().split("\n") if "\t" in line)
    role = roles.get(ns.member)
    independent = bool(ns.independent_mode)
    role_for(role, independent_mode=independent)
    with _independent_env(independent):
        return _run_player(ns, roles, role, independent=independent)


def _run_player(ns, roles: dict[str, str], role: str, *, independent: bool) -> int:
    from noema_client.client import NoemaClient

    from .agenda import AgendaManager
    from .orin_adapter import from_env, reflect
    from .persona import apply_reflection, load_or_seed, normalize_patch, patch_problem, prompt_block, rollback_to_version
    from .rsi import (
        RsiRatchet,
        apply_knob_deltas,
        atomic_write_json,
        build_session_dossier,
        knob_problem,
        load_agenda,
        load_or_init_knobs,
        maybe_revert_persona_on_epoch,
        save_agenda,
    )

    if Path(ns.member).name != ns.member or ns.member in ("", ".", ".."):
        raise ValueError("player member must be a single directory name")
    home = ns.root / ns.member
    _wait_outbox(home)  # validate before creating any mind state
    mind = home / "mind"
    stop = StopFlag()  # D-099: not a threading.Event, see StopFlag
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    spec = role_for(role, independent_mode=independent)
    persona = load_or_seed(mind, role)
    knobs = load_or_init_knobs(mind, persona.get("traits"))
    agenda = load_agenda(mind)
    ratchet = RsiRatchet(mind)

    def system_brief() -> str:
        return (prompt_block(persona) + " Mission: " + str(spec["mission"]) +
                " Only these actions are permitted: " + ", ".join(spec["allow"]) + ".")

    adapter = from_env(system_brief())
    adapter.independent_mode = independent
    adapter.allowed = frozenset(spec["allow"])
    adapter.default_args = dict(spec.get("args") or {})
    adapter.verbs = set(spec["verbs"])
    adapter.supply = set(spec.get("supply") or ())
    adapter.builds = tuple(spec.get("builds") or ())
    adapter.focus_tracks = tuple(spec.get("focus_tracks") or ())
    adapter.health.role = f"{persona['name']}-{role}"
    adapter.explorer = role == "surveyor"
    adapter.policy_knobs = dict(knobs)
    adapter.persona_traits = dict(persona.get("traits") or {})
    adapter.mind_dir = mind
    adapter.agenda_manager = AgendaManager.from_disk(mind)
    adapter.held_tracks = list(agenda.get("held_tracks") or ([agenda["held_track"]] if agenda.get("held_track") else []))[-2:]
    if adapter.held_tracks:
        adapter.held_track = adapter.held_tracks[-1]
    if agenda.get("build_room"):
        adapter.build_room = agenda["build_room"]
    from .embedder import default_embedder
    from .memory import Memory

    from .inference_scheduler import attach as attach_scheduler

    # T-2 (#395, D-129): with NOEMA_INFERENCE_SCHEDULER=1 every local model call joins one host-wide queue.
    embedder = attach_scheduler(adapter, member=ns.member, root=ns.root, embedder=default_embedder())
    if adapter.inference_scheduler is not None:
        print(json.dumps({"member": ns.member, "inference_scheduler": "on",
                          "db": str(adapter.inference_scheduler.db_path)}), flush=True)
    adapter.memory = Memory(mind, embedder=embedder)
    from .grounded_speech import from_env as speech_from_env

    adapter.speech_drafter = speech_from_env(os.environ, mind)  # T-8 (#401): None unless NOEMA_GROUNDED_SPEECH=1
    from .goal_planner import from_env as goal_from_env

    adapter.goal_planner = goal_from_env(os.environ, mind)  # T-7 (#400): asks only with NOEMA_GOAL_PLANNER=1; captures boundaries unless NOEMA_GOAL_BOUNDARY_LOG=0 (D-138)
    if independent:
        from . import planner

        adapter.world_map = None
        planner.PINNED_HOME = None
    else:
        from .memory import WorldMap

        adapter.world_map = WorldMap(ns.root)
    from .outcome_memory import OutcomeJournal

    adapter.outcome_journal = OutcomeJournal(mind)
    from .transitions import TransitionLog

    adapter.transition_log = TransitionLog.from_env(mind)  # D-078: None unless NOEMA_TRANSITION_LOG=1
    from .consequence import attach_shadow, close_shadow_session

    # C3 (#198): shadow mode needs the transition log on and NOEMA_CONSEQUENCE_SHADOW=1. It only reports.
    try:
        attach_shadow(adapter, mind)
    except Exception as exc:
        print(json.dumps({"member": ns.member, "consequence_error": type(exc).__name__}), flush=True)

    def on_turn(pid):
        if independent:
            from . import planner

            adapter.role_handles = {}
            planner.PINNED_HOME = None
            return set()
        record_self(ns.root, ns.member, pid)
        adapter.role_handles = role_handles(ns.root, roles)
        from . import planner

        pin = ns.root / "shared" / "home_org"
        planner.PINNED_HOME = pin.read_text().strip() or None if pin.exists() else None
        return cohort_ids(ns.root)

    adapter.on_turn = on_turn
    members = [ns.member] if independent else sorted(roles)
    jitter_s = 0.0 if independent else member_phase_jitter(ns.member, ns.turn_gap)
    cooldown, offset = stagger(
        members, ns.member, ns.cooldown, ns.turn_gap, jitter_s=jitter_s
    )
    print(json.dumps({"member": ns.member, "stagger_offset_s": offset, "cooldown_s": cooldown,
                      **({"independent_mode": True} if independent else {})}), flush=True)
    paced = PacedAdapter(adapter, stop, cooldown, duration=ns.session_seconds)  # D-099
    if stop.wait(offset):
        return 0
    print(json.dumps({"member": ns.member, "role": role, "persona": persona["name"], "persona_version": persona["version"]}), flush=True)
    resume_without_entry = False
    wake_delay = max(1.0, min(300.0, cooldown))
    while not stop.is_set():
        policy = build_policy(role, independent_mode=independent, config_home=home)
        client = _player_client(NoemaClient, home, policy)
        if not getattr(client, "_credential", None):
            print(json.dumps({"member": ns.member, "role": role, "status": "NO_CREDENTIAL"}), flush=True)
            return 3
        loop_breaks_before = int(adapter.stats.get("loop_break", 0))
        stats_at_start, memories_at_start = dict(adapter.stats), int(adapter.stats_mem)  # D-110
        reasons_at_start = dict(getattr(adapter, "stats_reason_codes", None) or {})  # T-4
        rejected_at_start = dict(getattr(adapter, "stats_choice_rejected", None) or {})
        goals_at_start = dict(getattr(adapter.goal_planner, "counts", None) or {})  # T-7
        cycle_wait_at_start = dict(getattr(adapter, "stats_cycle_wait", None) or {})  # CW-1 (#423)
        if adapter.transition_log is not None:
            adapter.transition_log.new_session()  # never pair turns across a reconnect or session boundary
        adapter.outcome_journal.begin_session()  # abandoned receipts stay unknown, never replayed
        close_shadow_session(adapter, None)  # turns left by a dropped session: learn budgets from them, score nothing
        paced.begin()
        try:
            report = client.play(duration=ns.session_seconds, cooldown=cooldown, adapter=paced, stop_event=stop,
                                 **({"enter": False} if resume_without_entry else {}))
        except Exception as exc:
            if not _is_transport_drop(exc):
                raise
            if getattr(policy, "wait_outbox", None) is not None:
                print(json.dumps({"member": ns.member, "status": "WAIT_OUTBOX_BLOCKED"}), flush=True)
                return 5
            print(json.dumps({"member": ns.member, "transport_drop": type(exc).__name__, "retry_in_s": cooldown}), flush=True)
            client.close() if hasattr(client, "close") else None
            stop.wait(cooldown)
            continue
        status = _outbox_status(report)
        if (getattr(policy, "wait_outbox", None) is not None
                and getattr(report, "stop_reason", None) == "transport_error"):
            status = "WAIT_OUTBOX_BLOCKED"
        wake = status in ("WAIT_OUTBOX_RECOVERED", "WAIT_OUTBOX_CURRENT")
        resume_without_entry = resume_without_entry or wake
        if status is not None:
            print(json.dumps({"member": ns.member, "status": status}), flush=True)
            if status == "WAIT_OUTBOX_BLOCKED":
                return 5
            # A receipt or a known vote is not a fresh success. Preserve any
            # preceding decisions for reconciliation, without grading the session.
            if not any(getattr(turn, "proposal", None) is not None for turn in report):
                adapter.turn_log = []
                stop.wait(wake_delay)
                continue
        report = paced.settle(report)
        line = report.as_dict()
        cut_short = wake or paced.declined == "stop" or line.get("stop_reason") == "user_interrupt"  # D-099: unit stop ended session
        # D-101: an INCIDENT or a PAUSE ended this session. Its fitness measures the world, not the persona: 663 such
        # sessions were scored as baseline samples (window 3), and the baselines of m01, m03 and m04 fell to 0.1458
        # during the long INCIDENTs. A canary scored on such sessions could be rolled back and its patch quarantined
        # for a world outage.
        # D-107: so does a session that met a world stop and ended another way (computed below, once `rej` exists).
        # D-114: and one in which the world refused everything it asked for, on world codes only.
        world_ended = line.get("stop_reason") in WORLD_STOPS
        if adapter.transition_log is not None:
            # C1 (#196): label this session's logged turns from the client's results. Must never end the loop.
            try:
                adapter.transition_log.record_outcomes(report)
            except Exception as exc:
                print(json.dumps({"member": ns.member, "transition_log_error": type(exc).__name__}), flush=True)
        consequence = close_shadow_session(adapter, report)  # C3: score this session, then fold it into the model
        outcomes = None
        try:
            outcomes = adapter.outcome_journal.reconcile(report, adapter.memory, adapter.agenda_manager)
            for track in outcomes.pop("confirmed_tracks", []):
                held = [t for t in adapter.held_tracks if t != track]
                adapter.held_tracks = (held + [track])[-2:]
                adapter.held_track = adapter.held_tracks[-1]
        except Exception as exc:
            # Preserve unknown settlement on local write/read failure. Never infer success.
            print(json.dumps({"member": ns.member, "outcome_error": type(exc).__name__}), flush=True)
        try:
            compacted = adapter.memory.compact() if adapter.memory is not None else 0
        except Exception:  # compaction must never end a session loop
            compacted = -1
        held_tracks = list(getattr(adapter, "held_tracks", None) or ([] if not getattr(adapter, "held_track", None) else [adapter.held_track]))
        if getattr(adapter, "agenda_manager", None) is not None:
            adapter.agenda_manager.save(
                mind,
                held_tracks=held_tracks,
                build_room=getattr(adapter, "build_room", None),
                updated_seq=adapter.health.last_source_sequence,
            )
        else:
            save_agenda(mind, {
                "held_track": held_tracks[-1] if held_tracks else None,
                "held_tracks": held_tracks,
                "build_room": getattr(adapter, "build_room", None),
                "epoch": agenda.get("epoch", 0),
                "steps": agenda.get("steps", []),
                "updated_seq": adapter.health.last_source_sequence,
            })
        persona, _reverted = maybe_revert_persona_on_epoch(
            mind, persona, ratchet, cycle=getattr(adapter, "last_cycle", None)
        )
        rej = rejection_summary(report)
        world_ended = world_ended or world_stop_met(rej)  # D-107
        world_ended = world_ended or world_refused_all(report)  # D-114
        dossier = build_session_dossier(
            role=role,
            role_verbs=set(spec["verbs"]),
            turn_log=list(getattr(adapter, "turn_log", [])),
            rejections=rej,
            stop_reason=line.get("stop_reason"),
            loop_breaks=max(0, int(adapter.stats.get("loop_break", 0)) - loop_breaks_before),
            deep_time_seen=dict(getattr(adapter, "deep_time_seen", {})),
        )
        # D-099: a session the stop cut short gives the ratchet no fitness sample. Its rates come from however
        # many turns ran before the restart, and one noisy sample can roll back a canary (3-session window).
        rsi_verdict = None if cut_short or world_ended else ratchet.evaluate_session(dossier, persona, knobs)
        accepted = False
        knob_patch = None  # D-105: what an accepted patch asked of the knobs, and what actually changed
        # D-103: why no reflection was accepted. "rejected" used to cover all of these, which hid three days in which
        # the model returned nothing at all.
        reflection = "not_due"  # a canary in flight, a rollback, RSI paused, or fewer than 5 turns
        adapter.last_reflection_route = None  # T-5: set by reflect(); cloud, no_cloud, local, local_abstain, ...
        reflection_fix: dict = {}  # D-108: a misnamed knob key renamed or dropped
        reflection_detail: dict = {}  # D-108: which check refused the patch, by key name only
        if rsi_verdict is None:
            pass
        elif rsi_verdict["verdict"] == "ROLLED_BACK":
            restored = rollback_to_version(mind, rsi_verdict["rollback_persona_version"])
            if restored is not None:
                persona = restored
            knobs = dict(rsi_verdict["rollback_knobs"])
            atomic_write_json(mind / "policy_knobs.json", knobs)
        elif ratchet.can_propose() and dossier["turns"] >= 5 and not stop.is_set():
            # A stopping unit exits instead: reflect() can wait 60 s on the cloud, as long as systemd's stop timeout.
            patch = reflect(adapter, persona, adapter.recent, dossier=dossier, knobs=knobs)
            patch, reflection_fix = normalize_patch(patch, role=role)  # D-108; D-111 drops knobs the role never reads
            reflection = "no_patch"  # no reply, an empty answer, or no JSON object in it
            if isinstance(patch, dict):
                reflection = "rejected"  # the patch failed the knob, registration or persona checks
                cand_knobs, knobs_ok = apply_knob_deltas(knobs, patch.get("knob_deltas"))
                if not knobs_ok:
                    reflection_detail = knob_problem(patch.get("knob_deltas")) or {"gate": "knobs"}
                if knobs_ok:
                    reg_ok, _sig = ratchet.register_candidate(patch, persona["version"] + 1)
                    if not reg_ok:
                        reflection_detail = {"gate": "register", "why": str(_sig)}
                    if reg_ok:
                        valid_seqs = set(dossier.get("valid_sequences") or []) or None
                        persona, accepted = apply_reflection(mind, persona, patch, valid_sequences=valid_seqs)
                        if accepted:
                            if patch.get("knob_deltas"):
                                knob_patch = {"asked": patch["knob_deltas"],
                                              "changed": {k: [knobs.get(k), v] for k, v in cand_knobs.items()
                                                          if knobs.get(k) != v}}
                            knobs = cand_knobs
                            atomic_write_json(mind / "policy_knobs.json", knobs)
                        else:
                            reflection_detail = patch_problem(patch) or {"gate": "persona"}
                            ratchet.state["candidate"] = None
                            ratchet.save()
        adapter.policy_knobs = dict(knobs)
        adapter.persona_traits = dict(persona.get("traits") or {})
        adapter.turn_log = []
        adapter.set_brief(system_brief())
        label = "accepted" if accepted else "skipped" if (cut_short or world_ended or stop.is_set()) else reflection
        reasons = reason_counts(getattr(adapter, "stats_reason_codes", None), reasons_at_start)
        rejected = reason_counts(getattr(adapter, "stats_choice_rejected", None), rejected_at_start)
        goals = reason_counts(getattr(adapter.goal_planner, "counts", None), goals_at_start)
        cycle_waits = reason_counts(getattr(adapter, "stats_cycle_wait", None), cycle_wait_at_start)
        print(json.dumps({"member": ns.member, "role": role, "actions": len(report),
                          "stop_reason": line.get("stop_reason"), "stop_detail": stop_detail(report),
                          "rejections": rej, "decisions": session_decisions(adapter.stats, stats_at_start),
                          "persona_version": persona["version"],
                          "memories_recalled": int(adapter.stats_mem) - memories_at_start,
                          "health": adapter.health.summary(), "memory_compacted": compacted,
                          "reflection": label,
                          **({"reflection_route": adapter.last_reflection_route}
                             if getattr(adapter, "last_reflection_route", None) else {}),
                          **({"reason_codes": {"version": REASON_CODES_VERSION, **reasons}} if reasons else {}),
                          **({"choice_rejected": rejected} if rejected else {}),
                          **({"goal_planner": goals} if goals else {}),
                          **({"cycle_wait": cycle_waits} if cycle_waits else {}),
                          "rsi": rsi_verdict,
                          **({"knob_patch": knob_patch} if knob_patch is not None else {}),
                          **({"reflection_fix": reflection_fix} if reflection_fix else {}),
                          **({"reflection_detail": reflection_detail} if reflection_detail and label == "rejected" else {}),
                          **({"outcomes": outcomes} if outcomes is not None else {}),
                          **({"consequence": consequence} if consequence is not None else {})},
                         default=str), flush=True)
        stop.wait(wake_delay if wake else ns.cooldown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
