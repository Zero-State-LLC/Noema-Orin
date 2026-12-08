from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from noema_orin.llama_terminal_receipt import (
    ISSUE_REF,
    SCHEMA_VERSION,
    IsolationViolationError,
    OomEvidence,
    _classify_terminal_state,
    main as cli_main,
    run_candidate_command,
    validate_candidate_slot,
    write_receipt_file,
)
from noema_orin.terminal_reservation import TerminalReservationStore, WorkKey


class LlamaTerminalReceiptTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name).resolve()

    def _write_cgroup(self, name: str, content: str) -> Path:
        path = self.root / name
        path.write_text(content, encoding="ascii")
        return path

    def test_clean_exit_receipt_ignores_child_self_report(self) -> None:
        code = (
            "import sys; "
            "sys.stdout.write('{\"terminal_state\":\"OOM_KILL\"}\\n'); "
            "sys.stderr.write('child-note\\n')"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-llama-01",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.schema_version, SCHEMA_VERSION)
        self.assertEqual(receipt.issue_ref, ISSUE_REF)
        self.assertEqual(receipt.terminal_state, "CLEAN_EXIT")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertTrue(receipt.scheduler_owned)
        self.assertTrue(receipt.non_resident)
        self.assertEqual(receipt.returncode, 0)
        self.assertIsNone(receipt.signal_num)
        self.assertIsNone(receipt.signal_name)
        self.assertFalse(receipt.timed_out)
        self.assertFalse(receipt.stop_requested)
        self.assertEqual(receipt.termination_cause, "clean_exit")
        self.assertGreaterEqual(receipt.wall_time_ms, 0.0)
        expected_out = b'{"terminal_state":"OOM_KILL"}\n'
        self.assertEqual(receipt.stdout.bytes_total, len(expected_out))
        self.assertEqual(receipt.stdout.sha256, hashlib.sha256(expected_out).hexdigest())
        self.assertFalse(receipt.stdout.truncated)
        self.assertEqual(receipt.stderr.preview, "child-note\n")
        parsed = json.loads(receipt.to_json())
        self.assertEqual(parsed["terminal_state"], "CLEAN_EXIT")

    def test_nonzero_exit_without_signal(self) -> None:
        receipt = run_candidate_command(
            [sys.executable, "-c", "import sys; sys.exit(42)"],
            candidate_slot="candidate-llama-02",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.terminal_state, "NONZERO_EXIT")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertEqual(receipt.returncode, 42)
        self.assertIsNone(receipt.signal_num)
        self.assertEqual(receipt.termination_cause, "nonzero_exit")

    def test_timeout_graceful_sigterm_before_sigkill(self) -> None:
        code = (
            "import signal, sys, time; "
            "signal.signal(signal.SIGTERM, lambda s, f: sys.exit(0)); "
            "time.sleep(10)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-timeout-grace",
            timeout_seconds=0.2,
            grace_seconds=1.5,
        )
        self.assertEqual(receipt.terminal_state, "TIMEOUT")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertTrue(receipt.timed_out)
        self.assertTrue(receipt.escalation_sent_sigterm)
        self.assertFalse(receipt.escalation_sent_sigkill)
        self.assertEqual(receipt.termination_cause, "scheduler_timeout_sigterm")

    def test_timeout_escalates_to_sigkill_when_sigterm_ignored(self) -> None:
        code = (
            "import signal, time; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "time.sleep(10)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-timeout-kill",
            timeout_seconds=0.4,
            grace_seconds=0.15,
        )
        self.assertEqual(receipt.terminal_state, "TIMEOUT")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertTrue(receipt.timed_out)
        self.assertTrue(receipt.escalation_sent_sigterm)
        self.assertTrue(receipt.escalation_sent_sigkill)
        self.assertEqual(receipt.returncode, -int(signal.SIGKILL))
        self.assertEqual(receipt.signal_num, int(signal.SIGKILL))
        self.assertEqual(receipt.signal_name, "SIGKILL")
        self.assertEqual(receipt.termination_cause, "scheduler_timeout_sigkill_escalation")

    def test_external_sigterm_negative_returncode(self) -> None:
        code = "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-sigterm-raw",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.terminal_state, "SIGTERM")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertEqual(receipt.returncode, -int(signal.SIGTERM))
        self.assertEqual(receipt.signal_num, int(signal.SIGTERM))
        self.assertEqual(receipt.signal_name, "SIGTERM")
        self.assertEqual(receipt.termination_cause, "external_sigterm")
        self.assertFalse(receipt.timed_out)

    def test_sigterm_exit_code_143_inferred(self) -> None:
        receipt = run_candidate_command(
            [sys.executable, "-c", "import sys; sys.exit(143)"],
            candidate_slot="candidate-sigterm-143",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.terminal_state, "SIGTERM")
        self.assertEqual(receipt.evidence_grade, "INFERRED")
        self.assertEqual(receipt.returncode, 143)
        self.assertEqual(receipt.signal_num, int(signal.SIGTERM))
        self.assertEqual(receipt.signal_name, "SIGTERM")
        self.assertEqual(receipt.termination_cause, "external_sigterm_exit_code")

    def test_scheduler_stop_event_triggers_sigterm(self) -> None:
        stop = threading.Event()
        timer = threading.Timer(0.15, stop.set)
        timer.start()
        self.addCleanup(timer.cancel)
        receipt = run_candidate_command(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            candidate_slot="candidate-stop-event",
            timeout_seconds=5.0,
            grace_seconds=1.0,
            stop_event=stop,
        )
        self.assertEqual(receipt.terminal_state, "SIGTERM")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertTrue(receipt.stop_requested)
        self.assertFalse(receipt.timed_out)
        self.assertTrue(receipt.escalation_sent_sigterm)
        self.assertFalse(receipt.escalation_sent_sigkill)
        self.assertEqual(receipt.termination_cause, "scheduler_stop_sigterm")

    def test_oom_kill_corroborated_by_cgroup_oom_kill_delta(self) -> None:
        cg = self._write_cgroup(
            "memory.events",
            "low 0\nhigh 0\nmax 0\noom 0\noom_kill 0\noom_group_kill 0\n",
        )
        code = (
            "import os, pathlib, signal, sys; "
            "pathlib.Path(sys.argv[1]).write_text("
            "'low 0\\nhigh 0\\nmax 1\\noom 1\\noom_kill 1\\noom_group_kill 0\\n', encoding='ascii'); "
            "os.kill(os.getpid(), signal.SIGKILL)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code, str(cg)],
            candidate_slot="candidate-oom-corroborated",
            timeout_seconds=5.0,
            cgroup_memory_events_path=cg,
        )
        self.assertEqual(receipt.terminal_state, "OOM_KILL")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertEqual(receipt.returncode, -int(signal.SIGKILL))
        self.assertEqual(receipt.signal_num, int(signal.SIGKILL))
        self.assertEqual(receipt.signal_name, "SIGKILL")
        self.assertEqual(receipt.termination_cause, "cgroup_oom_kill")
        self.assertEqual(receipt.oom_evidence.attribution, "OOM_KILL_CORROBORATED")
        self.assertEqual(receipt.oom_evidence.evidence_grade, "OBSERVED")
        self.assertTrue(receipt.oom_evidence.cgroup_events_probed)
        self.assertEqual(receipt.oom_evidence.oom_kill_before, 0)
        self.assertEqual(receipt.oom_evidence.oom_kill_after, 1)
        self.assertEqual(receipt.oom_evidence.oom_kill_delta, 1)
        self.assertIsNone(receipt.oom_evidence.probe_error)

    def test_oom_kill_exit_137_with_oom_group_kill_delta_is_inferred(self) -> None:
        cg = self._write_cgroup(
            "memory.events.group",
            "oom 0\noom_kill 0\noom_group_kill 0\n",
        )
        code = (
            "import pathlib, sys; "
            "pathlib.Path(sys.argv[1]).write_text("
            "'oom 1\\noom_kill 0\\noom_group_kill 1\\n', encoding='ascii'); "
            "sys.exit(137)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code, str(cg)],
            candidate_slot="candidate-oom-137",
            timeout_seconds=5.0,
            cgroup_memory_events_path=cg,
        )
        self.assertEqual(receipt.terminal_state, "OOM_KILL")
        self.assertEqual(receipt.evidence_grade, "INFERRED")
        self.assertEqual(receipt.returncode, 137)
        self.assertEqual(receipt.oom_evidence.attribution, "OOM_KILL_CORROBORATED")
        self.assertEqual(receipt.oom_evidence.oom_group_kill_delta, 1)

    def test_plain_sigkill_with_zero_cgroup_delta_never_fabricates_oom_kill(self) -> None:
        cg = self._write_cgroup(
            "memory.events.zero",
            "oom 0\noom_kill 2\noom_group_kill 0\n",
        )
        # Child tries to spoof OOM via stderr before SIGKILL.
        code = (
            "import os, signal, sys; "
            "sys.stderr.write('Out of memory: Killed process (OOM_KILL)\\n'); "
            "sys.stderr.flush(); "
            "os.kill(os.getpid(), signal.SIGKILL)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-sigkill-plain",
            timeout_seconds=5.0,
            cgroup_memory_events_path=cg,
        )
        self.assertEqual(receipt.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(receipt.evidence_grade, "OBSERVED")
        self.assertEqual(receipt.termination_cause, "sigkill_no_oom_delta")
        self.assertEqual(receipt.oom_evidence.attribution, "NO_OOM_DELTA_OBSERVED")
        self.assertEqual(receipt.oom_evidence.oom_kill_before, 2)
        self.assertEqual(receipt.oom_evidence.oom_kill_after, 2)
        self.assertEqual(receipt.oom_evidence.oom_kill_delta, 0)

    def test_sigkill_without_cgroup_path_fails_closed_not_computable(self) -> None:
        code = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-sigkill-nocgroup",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(receipt.evidence_grade, "NOT_COMPUTABLE")
        self.assertEqual(receipt.termination_cause, "sigkill_oom_not_computable")
        self.assertEqual(receipt.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(receipt.oom_evidence.evidence_grade, "NOT_COMPUTABLE")
        self.assertFalse(receipt.oom_evidence.cgroup_events_probed)
        self.assertEqual(receipt.oom_evidence.probe_error, "cgroup_path_unconfigured")

    def test_malformed_missing_unreadable_and_regressed_cgroup_fail_closed(self) -> None:
        sigkill_cmd = [sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"]

        # 1. Missing cgroup file
        missing = self.root / "nonexistent.memory.events"
        r_missing = run_candidate_command(
            sigkill_cmd,
            candidate_slot="candidate-cg-missing",
            timeout_seconds=5.0,
            cgroup_memory_events_path=missing,
        )
        self.assertEqual(r_missing.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(r_missing.evidence_grade, "NOT_COMPUTABLE")
        self.assertEqual(r_missing.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(r_missing.oom_evidence.probe_error, "cgroup_file_missing")

        # 2. Malformed cgroup file (bad syntax)
        malformed = self._write_cgroup("memory.events.bad", "oom_kill not_an_int\n")
        r_bad = run_candidate_command(
            sigkill_cmd,
            candidate_slot="candidate-cg-bad",
            timeout_seconds=5.0,
            cgroup_memory_events_path=malformed,
        )
        self.assertEqual(r_bad.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(r_bad.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(r_bad.oom_evidence.probe_error, "cgroup_parse_error")

        # 3. Missing oom_kill key
        no_key = self._write_cgroup("memory.events.nokey", "low 0\nhigh 0\n")
        r_nokey = run_candidate_command(
            sigkill_cmd,
            candidate_slot="candidate-cg-nokey",
            timeout_seconds=5.0,
            cgroup_memory_events_path=no_key,
        )
        self.assertEqual(r_nokey.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(r_nokey.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(r_nokey.oom_evidence.probe_error, "cgroup_oom_kill_key_missing")

        # 4. Counter regression (after < before)
        regressed = self._write_cgroup("memory.events.regress", "oom_kill 5\n")
        regress_code = (
            "import os, pathlib, signal, sys; "
            "pathlib.Path(sys.argv[1]).write_text('oom_kill 2\\n', encoding='ascii'); "
            "os.kill(os.getpid(), signal.SIGKILL)"
        )
        r_regress = run_candidate_command(
            [sys.executable, "-c", regress_code, str(regressed)],
            candidate_slot="candidate-cg-regress",
            timeout_seconds=5.0,
            cgroup_memory_events_path=regressed,
        )
        self.assertEqual(r_regress.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(r_regress.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(r_regress.oom_evidence.probe_error, "cgroup_counter_regressed")

        # 5. Unreadable file (chmod 0o000; if running as root, mock PermissionError via os.open)
        unreadable = self._write_cgroup("memory.events.unreadable", "oom_kill 0\n")
        os.chmod(unreadable, 0o000)
        self.addCleanup(lambda: os.chmod(unreadable, 0o600))
        if os.geteuid() != 0:
            r_unreadable = run_candidate_command(
                sigkill_cmd,
                candidate_slot="candidate-cg-unreadable",
                timeout_seconds=5.0,
                cgroup_memory_events_path=unreadable,
            )
            self.assertEqual(r_unreadable.terminal_state, "SIGKILL_UNATTRIBUTED")
            self.assertEqual(r_unreadable.oom_evidence.attribution, "NOT_COMPUTABLE")
            self.assertEqual(r_unreadable.oom_evidence.probe_error, "cgroup_file_unreadable")

    def test_symlinked_cgroup_and_receipt_paths_rejected(self) -> None:
        real_cg = self._write_cgroup("real.memory.events", "oom_kill 0\n")
        link_cg = self.root / "link.memory.events"
        link_cg.symlink_to(real_cg)

        with self.assertRaises(IsolationViolationError):
            run_candidate_command(
                [sys.executable, "-c", "pass"],
                candidate_slot="candidate-sym-cg",
                cgroup_memory_events_path=link_cg,
            )

        real_dir = self.root / "real_dir"
        real_dir.mkdir()
        (real_dir / "memory.events").write_text("oom_kill 0\n", encoding="ascii")
        link_dir = self.root / "link_dir"
        link_dir.symlink_to(real_dir, target_is_directory=True)

        with self.assertRaises(IsolationViolationError):
            run_candidate_command(
                [sys.executable, "-c", "pass"],
                candidate_slot="candidate-sym-cg-dir",
                cgroup_memory_events_path=link_dir / "memory.events",
            )

        receipt_target = self.root / "receipt.real.json"
        receipt_link = self.root / "receipt.link.json"
        receipt_link.symlink_to(receipt_target)

        with self.assertRaises(IsolationViolationError):
            run_candidate_command(
                [sys.executable, "-c", "pass"],
                candidate_slot="candidate-sym-receipt",
                receipt_output_path=receipt_link,
            )

        with self.assertRaises(IsolationViolationError):
            run_candidate_command(
                [sys.executable, "-c", "pass"],
                candidate_slot="candidate-sym-receipt-dir",
                receipt_output_path=link_dir / "receipt.json",
            )

        # Valid non-symlink receipt output path writes 0600 JSON matching receipt.
        valid_receipt_path = self.root / "valid_receipt.json"
        receipt = run_candidate_command(
            [sys.executable, "-c", "pass"],
            candidate_slot="candidate-valid-receipt",
            receipt_output_path=valid_receipt_path,
        )
        self.assertTrue(valid_receipt_path.is_file())
        self.assertEqual(stat.S_IMODE(valid_receipt_path.stat().st_mode), 0o600)
        self.assertEqual(json.loads(valid_receipt_path.read_text(encoding="utf-8")), receipt.to_dict())

    def test_resident_slots_and_services_refused_before_spawn(self) -> None:
        marker = self.root / "must_not_exist"
        forbidden_slots = [
            "m01",
            "m02",
            "m03",
            "m04",
            "m05",
            "m06",
            "M01",
            "maint",
            "noema-player@m01",
            "noema-player@m01.timer",
            "noema-player@m06.service",
            "noema-llama-server",
            "noema-llama-server.service",
            "noema-llama-server.socket",
            "foo-noema-llama-server",
            "noema-maint-patrol",
            "noema-players.target",
            "noema-memory-sync",
            "lab-m03-probe",
            "lab-maint-probe",
            "",
            "bad slot with spaces",
        ]
        for slot in forbidden_slots:
            with self.subTest(slot=slot):
                with self.assertRaises(IsolationViolationError):
                    validate_candidate_slot(slot)
                with self.assertRaises(IsolationViolationError):
                    run_candidate_command(
                        [sys.executable, "-c", f"open({str(marker)!r}, 'w').write('ran')"],
                        candidate_slot=slot,
                    )
        self.assertFalse(marker.exists())

        for bad_cmd in (
            ["systemctl", "--user", "status", "noema-llama-server"],
            ["/bin/sh", "-c", "systemctl --user list-units"],
            [sys.executable, "-c", "pass", "noema-player@m02"],
            [sys.executable, "-c", "pass", "--unit=noema-player@m03"],
            [sys.executable, "-c", "pass", "noema-llama-server"],
        ):
            with self.subTest(bad_cmd=bad_cmd):
                with self.assertRaises(IsolationViolationError):
                    run_candidate_command(bad_cmd, candidate_slot="candidate-safe-slot")

    def test_bounded_output_truncation_secret_redaction_and_env_isolation(self) -> None:
        code = (
            "import os, sys; "
            "sys.stdout.write('ENV=' + os.environ.get('NOEMA_TOKEN', 'ABSENT') + '\\n'); "
            "sys.stdout.write('NOEMA_TOKEN=tok_supersecret123 Bearer eyJsecretToken999\\n'); "
            "sys.stdout.write('PASSWD=p_secret_1 COOKIE=sess_secret_2 PRIVATE_KEY=priv_secret_4\\n'); "
            "sys.stdout.write('A' * 25000); "
            "sys.stderr.write('Authorization: Bearer super_secret_err_tok\\n'); "
            "sys.stderr.write('Cookie: sid=cookie_hdr_3; theme=dark\\n')"
        )
        with mock.patch.dict(os.environ, {"NOEMA_TOKEN": "parent_live_secret_value"}):
            receipt = run_candidate_command(
                [sys.executable, "-c", code],
                candidate_slot="candidate-bounded-out",
                timeout_seconds=5.0,
                max_output_bytes=256,
            )
        self.assertEqual(receipt.terminal_state, "CLEAN_EXIT")
        self.assertTrue(receipt.stdout.truncated)
        self.assertEqual(receipt.stdout.bytes_captured, 256)
        self.assertGreater(receipt.stdout.bytes_total, 25000)
        self.assertIn("ENV=ABSENT", receipt.stdout.preview)
        raw_json = receipt.to_json()
        for leaked in (
            "parent_live_secret_value",
            "tok_supersecret123",
            "eyJsecretToken999",
            "p_secret_1",
            "sess_secret_2",
            "priv_secret_4",
            "super_secret_err_tok",
            "cookie_hdr_3",
        ):
            self.assertNotIn(leaked, raw_json)
        self.assertIn("[REDACTED]", receipt.stdout.preview)
        self.assertIn("[REDACTED]", receipt.stderr.preview)

        with self.assertRaises(IsolationViolationError):
            run_candidate_command(
                [sys.executable, "-c", "pass"],
                candidate_slot="candidate-secret-env",
                extra_env={"NOEMA_TOKEN": "forbidden"},
            )

    def test_reservation_store_integration_preserves_d124_invariants(self) -> None:
        db_path = self.root / "reservations.db"
        store = TerminalReservationStore.initialize(db_path)

        key_ok = WorkKey("candidate.scope", "llama_cpp_candidate", "gen-1", "req-clean-1")
        r_ok = run_candidate_command(
            [sys.executable, "-c", "pass"],
            candidate_slot="candidate-res-ok",
            reservation_store=store,
            work_key=key_ok,
        )
        self.assertEqual(r_ok.terminal_state, "CLEAN_EXIT")
        self.assertEqual(r_ok.reservation_state, "COMPLETED")
        self.assertEqual(store.status(key_ok), "COMPLETED")

        # D-124: timeout NEVER commits COMPLETED; hold stays RUNNING fail-closed.
        key_timeout = WorkKey("candidate.scope", "llama_cpp_candidate", "gen-1", "req-timeout-2")
        r_to = run_candidate_command(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            candidate_slot="candidate-res-timeout",
            timeout_seconds=0.15,
            grace_seconds=0.15,
            reservation_store=store,
            work_key=key_timeout,
        )
        self.assertEqual(r_to.terminal_state, "TIMEOUT")
        self.assertEqual(r_to.reservation_state, "RUNNING")
        self.assertEqual(store.status(key_timeout), "RUNNING")

    def test_mid_run_cgroup_symlink_swap_fails_closed_not_computable(self) -> None:
        real_cg = self._write_cgroup("swap.memory.events", "oom_kill 0\n")
        forged_cg = self._write_cgroup("forged.memory.events", "oom_kill 99\n")
        code = (
            "import os, pathlib, signal, sys; "
            "p = pathlib.Path(sys.argv[1]); "
            "p.unlink(); "
            "p.symlink_to(sys.argv[2]); "
            "os.kill(os.getpid(), signal.SIGKILL)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code, str(real_cg), str(forged_cg)],
            candidate_slot="candidate-toctou-symlink",
            timeout_seconds=5.0,
            cgroup_memory_events_path=real_cg,
        )
        self.assertEqual(receipt.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(receipt.evidence_grade, "NOT_COMPUTABLE")
        self.assertEqual(receipt.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(receipt.oom_evidence.probe_error, "cgroup_path_symlink_rejected")

    def test_chatty_child_cannot_starve_timeout(self) -> None:
        code = (
            "import sys; "
            "chunk = 'X' * 4096\n"
            "while True:\n"
            "    sys.stdout.write(chunk)\n"
            "    sys.stdout.flush()\n"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-chatty-timeout",
            timeout_seconds=0.25,
            grace_seconds=0.2,
            max_output_bytes=512,
        )
        self.assertEqual(receipt.terminal_state, "TIMEOUT")
        self.assertTrue(receipt.timed_out)
        self.assertTrue(receipt.stdout.truncated)
        self.assertEqual(receipt.stdout.bytes_captured, 512)
        self.assertGreater(receipt.stdout.bytes_total, 512)

    def _assert_pid_gone(self, pid: int, timeout: float = 2.0) -> None:
        import time

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.02)
        self.fail(f"grandchild pid {pid} survived teardown")

    def test_grandchild_holding_stdout_open_and_ignoring_sigterm_does_not_deadlock_or_leak(self) -> None:
        pid_file = self.root / "grandchild_clean.pid"
        code = (
            "import pathlib, subprocess, sys; "
            "gc = subprocess.Popen([sys.executable, '-c', "
            "'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']); "
            "pathlib.Path(sys.argv[1]).write_text(str(gc.pid), encoding='ascii'); "
            "sys.stdout.write('leader-done\\n'); sys.stdout.flush()"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code, str(pid_file)],
            candidate_slot="candidate-grandchild-clean",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.terminal_state, "CLEAN_EXIT")
        self.assertFalse(receipt.timed_out)
        self.assertLess(receipt.wall_time_ms, 2500.0)
        self.assertIn("leader-done", receipt.stdout.preview)
        gc_pid = int(pid_file.read_text(encoding="ascii").strip())
        self._assert_pid_gone(gc_pid)

    def test_timeout_graceful_leader_still_kills_grandchild_ignoring_sigterm(self) -> None:
        pid_file = self.root / "grandchild_timeout.pid"
        code = (
            "import pathlib, signal, subprocess, sys, time; "
            "signal.signal(signal.SIGTERM, lambda s, f: sys.exit(0)); "
            "gc = subprocess.Popen([sys.executable, '-c', "
            "'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']); "
            "pathlib.Path(sys.argv[1]).write_text(str(gc.pid), encoding='ascii'); "
            "time.sleep(10)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code, str(pid_file)],
            candidate_slot="candidate-grandchild-timeout",
            timeout_seconds=0.35,
            grace_seconds=1.0,
        )
        self.assertEqual(receipt.terminal_state, "TIMEOUT")
        self.assertTrue(receipt.escalation_sent_sigterm)
        self.assertFalse(receipt.escalation_sent_sigkill)
        gc_pid = int(pid_file.read_text(encoding="ascii").strip())
        self._assert_pid_gone(gc_pid)

    def test_stop_event_graceful_sigterm_exit_zero_is_sigterm_and_not_completed_d124(self) -> None:
        db_path = self.root / "stop_d124.db"
        store = TerminalReservationStore.initialize(db_path)
        key = WorkKey("candidate.scope", "llama_cpp_candidate", "gen-1", "req-stop-grace")
        stop = threading.Event()
        ready = self.root / "stop_d124.ready"
        done = threading.Event()
        self.addCleanup(done.set)

        def stop_once_handler_installed() -> None:
            # A fixed 0.25 s timer raced interpreter start-up on slow runners: SIGTERM could land before the
            # handler existed, so the child died with -15 instead of exiting 0 (flaked on CI 2026-12-08).
            deadline = time.monotonic() + 10.0
            while not done.is_set() and time.monotonic() < deadline:
                if ready.exists():
                    stop.set()
                    return
                time.sleep(0.01)

        waiter = threading.Thread(target=stop_once_handler_installed, daemon=True)
        waiter.start()
        code = (
            "import pathlib, signal, sys, time; "
            "signal.signal(signal.SIGTERM, lambda s, f: sys.exit(0)); "
            f"pathlib.Path({str(ready)!r}).touch(); "
            "time.sleep(10)"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-stop-grace-d124",
            timeout_seconds=5.0,
            grace_seconds=1.5,
            stop_event=stop,
            reservation_store=store,
            work_key=key,
        )
        self.assertEqual(receipt.terminal_state, "SIGTERM")
        self.assertEqual(receipt.termination_cause, "scheduler_stop_sigterm_graceful_exit")
        self.assertTrue(receipt.stop_requested)
        self.assertTrue(receipt.escalation_sent_sigterm)
        self.assertFalse(receipt.escalation_sent_sigkill)
        self.assertEqual(receipt.reservation_state, "RUNNING")
        self.assertEqual(store.status(key), "RUNNING")

    def test_stop_requested_after_unrelated_exit_does_not_fabricate_sigterm(self) -> None:
        oom_na = OomEvidence(
            attribution="NOT_APPLICABLE",
            evidence_grade="NOT_COMPUTABLE",
            cgroup_events_probed=False,
            oom_kill_before=None,
            oom_kill_after=None,
            oom_kill_delta=None,
            oom_group_kill_before=None,
            oom_group_kill_after=None,
            oom_group_kill_delta=None,
            probe_error=None,
        )
        state, grade, cause, sig_num, sig_name = _classify_terminal_state(
            returncode=42,
            timed_out=False,
            stop_requested=True,
            sent_sigterm=False,
            sent_sigkill=False,
            oom_evidence=oom_na,
        )
        self.assertEqual(state, "NONZERO_EXIT")
        self.assertEqual(grade, "OBSERVED")
        self.assertEqual(cause, "nonzero_exit")
        self.assertIsNone(sig_num)
        self.assertIsNone(sig_name)

        state0, _, cause0, _, _ = _classify_terminal_state(
            returncode=0,
            timed_out=False,
            stop_requested=True,
            sent_sigterm=False,
            sent_sigkill=False,
            oom_evidence=oom_na,
        )
        self.assertEqual(state0, "CLEAN_EXIT")
        self.assertEqual(cause0, "clean_exit")

    def test_fifo_cgroup_and_receipt_paths_reject_without_hanging_and_0644_tightened(self) -> None:
        cg_fifo = self.root / "memory.events.fifo"
        rc_fifo = self.root / "receipt.fifo"
        os.mkfifo(cg_fifo)
        os.mkfifo(rc_fifo)

        sigkill_cmd = [sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"]
        receipt = run_candidate_command(
            sigkill_cmd,
            candidate_slot="candidate-fifo-cg",
            timeout_seconds=5.0,
            cgroup_memory_events_path=cg_fifo,
        )
        self.assertEqual(receipt.terminal_state, "SIGKILL_UNATTRIBUTED")
        self.assertEqual(receipt.evidence_grade, "NOT_COMPUTABLE")
        self.assertEqual(receipt.oom_evidence.attribution, "NOT_COMPUTABLE")
        self.assertEqual(receipt.oom_evidence.probe_error, "cgroup_non_regular_file")

        with self.assertRaises(IsolationViolationError):
            run_candidate_command(
                [sys.executable, "-c", "pass"],
                candidate_slot="candidate-fifo-rc",
                receipt_output_path=rc_fifo,
            )

        with self.assertRaises(IsolationViolationError):
            write_receipt_file(rc_fifo, receipt)

        existing = self.root / "preexisting_0644.json"
        existing.write_text("stale", encoding="utf-8")
        os.chmod(existing, 0o644)
        self.assertEqual(stat.S_IMODE(existing.stat().st_mode), 0o644)
        clean_receipt = run_candidate_command(
            [sys.executable, "-c", "pass"],
            candidate_slot="candidate-chmod-tighten",
            receipt_output_path=existing,
        )
        self.assertEqual(stat.S_IMODE(existing.stat().st_mode), 0o600)
        self.assertEqual(json.loads(existing.read_text(encoding="utf-8")), clean_receipt.to_dict())

    def test_json_formatted_credentials_are_redacted(self) -> None:
        code = (
            "import json, sys; "
            "sys.stdout.write(json.dumps({"
            "'api_key': 'example-private-value-123456', "
            "'token': 'secret-tok-999', "
            "'nested': {'password': 'json-pass-value'}"
            "}) + '\\n'); "
            "sys.stderr.write(\"{'client_secret': 'single-quoted-sec-777'}\\n\")"
        )
        receipt = run_candidate_command(
            [sys.executable, "-c", code],
            candidate_slot="candidate-json-redact",
            timeout_seconds=5.0,
        )
        self.assertEqual(receipt.terminal_state, "CLEAN_EXIT")
        raw_json = receipt.to_json()
        for secret in (
            "example-private-value-123456",
            "secret-tok-999",
            "json-pass-value",
            "single-quoted-sec-777",
        ):
            self.assertNotIn(secret, raw_json)
        parsed_preview = json.loads(receipt.stdout.preview)
        self.assertEqual(parsed_preview["api_key"], "[REDACTED]")
        self.assertEqual(parsed_preview["token"], "[REDACTED]")
        self.assertEqual(parsed_preview["nested"]["password"], "[REDACTED]")
        self.assertIn("[REDACTED]", receipt.stderr.preview)

    def test_cli_sigterm_routes_through_stop_event_and_terminates_child(self) -> None:
        child_pid_file = self.root / "cli_child.pid"
        child_code = (
            "import os, pathlib, time, sys; "
            "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()), encoding='ascii'); "
            "time.sleep(30)"
        )
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        cli_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "noema_orin.llama_terminal_receipt",
                "--candidate-slot",
                "candidate-cli-sigterm",
                "--timeout",
                "10",
                "--grace",
                "1.0",
                "--",
                sys.executable,
                "-c",
                child_code,
                str(child_pid_file),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            deadline = time.monotonic() + 5.0
            while not child_pid_file.exists() or not child_pid_file.read_text(encoding="ascii").strip():
                if time.monotonic() >= deadline:
                    self.fail("child process did not write pid file in time")
                time.sleep(0.02)
            child_pid = int(child_pid_file.read_text(encoding="ascii").strip())

            cli_proc.send_signal(signal.SIGTERM)
            stdout, stderr = cli_proc.communicate(timeout=5.0)
        finally:
            if cli_proc.poll() is None:
                cli_proc.kill()
                cli_proc.wait()

        self.assertEqual(cli_proc.returncode, 1, msg=f"stderr={stderr!r}")
        lines = stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, msg=f"stdout={stdout!r}, stderr={stderr!r}")
        payload = json.loads(lines[0])
        self.assertEqual(payload["terminal_state"], "SIGTERM")
        self.assertTrue(payload["stop_requested"])
        self.assertTrue(payload["escalation_sent_sigterm"])
        self.assertEqual(payload["termination_cause"], "scheduler_stop_sigterm")
        self._assert_pid_gone(child_pid)

    def test_cli_main_emits_single_json_receipt(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            rc = cli_main([
                "--candidate-slot",
                "candidate-cli-01",
                "--timeout",
                "5",
                "--",
                sys.executable,
                "-c",
                "print('hello-cli')",
            ])
        self.assertEqual(rc, 0)
        lines = buf.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        payload = json.loads(lines[0])
        self.assertEqual(payload["terminal_state"], "CLEAN_EXIT")
        self.assertEqual(payload["candidate_slot"], "candidate-cli-01")
        self.assertTrue(payload["scheduler_owned"])


if __name__ == "__main__":
    unittest.main()
