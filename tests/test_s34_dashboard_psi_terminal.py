"""Slice S34: Dashboard PSI kernel qualification & non-resident terminal-receipt health indicators."""
from __future__ import annotations

import gzip
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from noema_orin.dashboard.state import (
    DashboardStateReader,
    read_terminal_receipt_summary,
    summarize_psi_qualification,
)

REPO = Path(__file__).resolve().parents[1]
_NC = "NOT_COMPUTABLE"


class _FakeProbe:
    def __init__(self, entries: dict[str, object]) -> None:
        self.entries = entries

    def read_text(self, path: str) -> str:
        if path not in self.entries:
            raise FileNotFoundError(path)
        val = self.entries[path]
        if isinstance(val, BaseException):
            raise val
        return str(val)


def _valid_psi_probe(*, config_line: str = "CONFIG_PSI=y", mem_avg10: str = "0.25") -> _FakeProbe:
    return _FakeProbe(
        {
            "/proc/pressure/cpu": "some avg10=1.20 avg60=0.50 avg300=0.20 total=500000\n",
            "/proc/pressure/memory": (
                f"some avg10={mem_avg10} avg60=0.10 avg300=0.05 total=200000\n"
                "full avg10=0.05 avg60=0.02 avg300=0.01 total=40000\n"
            ),
            "/proc/pressure/io": (
                "some avg10=0.10 avg60=0.05 avg300=0.02 total=120000\n"
                "full avg10=0.02 avg60=0.01 avg300=0.00 total=15000\n"
            ),
            "/proc/config": f"# kernel config\n{config_line}\n# SENTINEL_KERNEL_LINE_SECRET\n",
        }
    )


class S34DashboardPsiTerminalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.root = self.base / "noema-players"
        self.cfg = self.base / "cfg"
        (self.root / "shared").mkdir(parents=True, exist_ok=True)
        (self.root / "logs").mkdir(parents=True, exist_ok=True)
        self.cfg.mkdir(parents=True, exist_ok=True)

    def _make_reader(self, **kwargs) -> DashboardStateReader:
        defaults = {
            "root": self.root,
            "config_dir": self.cfg,
            "llama_base_url": "",
            "sysfs_probe": _FakeProbe({}),
        }
        defaults.update(kwargs)
        return DashboardStateReader(**defaults)

    def test_psi_summary_observed_and_fail_closed_states(self):
        ok = summarize_psi_qualification(probe=_valid_psi_probe(mem_avg10="1.75"))
        self.assertEqual(ok["status"], "OBSERVED")
        self.assertEqual(ok["evidence_grade"], "OBSERVED")
        self.assertTrue(ok["psi_kernel_qualified"])
        self.assertEqual(ok["reason_code"], "ok")
        self.assertEqual(ok["mem_some_avg10"], 1.75)
        dumped_ok = json.dumps(ok)
        self.assertNotIn("CONFIG_PSI", dumped_ok)
        self.assertNotIn("SENTINEL_KERNEL_LINE_SECRET", dumped_ok)
        self.assertNotIn("/proc/", dumped_ok)

        disabled = summarize_psi_qualification(probe=_valid_psi_probe(config_line="# CONFIG_PSI is not set"))
        self.assertEqual(disabled["status"], _NC)
        self.assertEqual(disabled["evidence_grade"], _NC)
        self.assertFalse(disabled["psi_kernel_qualified"])
        self.assertEqual(disabled["reason_code"], "config_psi_disabled")
        self.assertNotIn("mem_some_avg10", disabled)

        missing = summarize_psi_qualification(probe=_FakeProbe({}))
        self.assertEqual(missing["status"], _NC)
        self.assertEqual(missing["evidence_grade"], _NC)
        self.assertFalse(missing["psi_kernel_qualified"])
        self.assertEqual(missing["reason_code"], "procfs_missing")
        self.assertNotIn("mem_some_avg10", missing)

        with patch("noema_orin.dashboard.state.qualify_psi_kernel", side_effect=RuntimeError("boom")):
            err = summarize_psi_qualification(probe=_FakeProbe({}))
        self.assertEqual(err["status"], _NC)
        self.assertEqual(err["evidence_grade"], _NC)
        self.assertFalse(err["psi_kernel_qualified"])
        self.assertEqual(err["reason_code"], "probe_error")

    def test_psi_summary_from_filesystem_proc_root_no_host_path_leak(self):
        proc = self.base / "fake_proc"
        (proc / "pressure").mkdir(parents=True)
        (proc / "pressure" / "cpu").write_text("some avg10=0.50 avg60=0.20 avg300=0.10 total=100\n", encoding="utf-8")
        (proc / "pressure" / "memory").write_text(
            "some avg10=0.42 avg60=0.10 avg300=0.05 total=200\n"
            "full avg10=0.01 avg60=0.00 avg300=0.00 total=10\n",
            encoding="utf-8",
        )
        (proc / "pressure" / "io").write_text(
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
            "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            encoding="utf-8",
        )
        (proc / "config.gz").write_bytes(gzip.compress(b"CONFIG_PSI=y\n"))

        reader = self._make_reader(sysfs_probe=None, psi_proc_root=proc)
        snap = reader.snapshot()
        psi = snap["qualification_health"]["psi"]
        self.assertEqual(psi["evidence_grade"], "OBSERVED")
        self.assertTrue(psi["psi_kernel_qualified"])
        self.assertEqual(psi["mem_some_avg10"], 0.42)
        self.assertNotIn(str(self.base), json.dumps(snap["qualification_health"]))

    def test_terminal_receipt_observed_and_zero_secret_or_path_leakage(self):
        receipt_path = self.base / "nonresident_terminal_receipt.json"
        receipt_path.write_text(
            json.dumps(
                {
                    "evidence_grade": "OBSERVED",
                    "terminal_state": "OOM_KILLED",
                    "termination_cause": "cgroup_oom_kill",
                    "candidate_slot": "slot-1",
                    "oom_attribution": "cgroup_oom",
                    "stdout_preview": "SECRET_STDOUT_PREVIEW_999",
                    "stderr_preview": "SECRET_STDERR_TRACEBACK_888",
                    "host_path": "/home/orin/secret/model.gguf",
                    "api_token": "SECRET_TOKEN_777",
                }
            ),
            encoding="utf-8",
        )

        reader = self._make_reader(
            sysfs_probe=_valid_psi_probe(),
            terminal_receipt_path=receipt_path,
        )
        snap = reader.snapshot()
        tr = snap["qualification_health"]["terminal_receipt"]
        self.assertEqual(
            tr,
            {
                "evidence_grade": "OBSERVED",
                "terminal_state": "OOM_KILLED",
                "termination_cause": "cgroup_oom_kill",
                "candidate_slot": "slot-1",
                "oom_attribution": "cgroup_oom",
                "reason_code": "ok",
            },
        )
        dumped = json.dumps(snap)
        for forbidden in (
            "SECRET_STDOUT_PREVIEW_999",
            "SECRET_STDERR_TRACEBACK_888",
            "/home/orin/secret/model.gguf",
            "SECRET_TOKEN_777",
            str(receipt_path),
        ):
            self.assertNotIn(forbidden, dumped)

    def test_terminal_receipt_env_var_and_default_path_resolution(self):
        env_receipt = self.base / "env_receipt.json"
        env_receipt.write_text(
            json.dumps(
                {
                    "evidence_grade": "OBSERVED",
                    "terminal_state": "COMPLETED",
                    "termination_cause": "clean_exit",
                    "candidate_slot": 2,
                    "oom_attribution": False,
                }
            ),
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"NOEMA_TERMINAL_RECEIPT_PATH": str(env_receipt)}, clear=False):
            snap = self._make_reader().snapshot()
        tr = snap["qualification_health"]["terminal_receipt"]
        self.assertEqual(tr["evidence_grade"], "OBSERVED")
        self.assertEqual(tr["terminal_state"], "COMPLETED")
        self.assertEqual(tr["candidate_slot"], "2")
        self.assertEqual(tr["oom_attribution"], "none")
        self.assertNotIn(str(env_receipt), json.dumps(snap))

        # Default path under root/shared/terminal_receipt.json when env var is unset
        default_receipt = self.root / "shared" / "terminal_receipt.json"
        default_receipt.write_text(
            json.dumps({"evidence_grade": "OBSERVED", "terminal_state": "EXITED"}),
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"NOEMA_TERMINAL_RECEIPT_PATH": ""}, clear=False):
            snap2 = self._make_reader().snapshot()
        tr2 = snap2["qualification_health"]["terminal_receipt"]
        self.assertEqual(tr2["evidence_grade"], "OBSERVED")
        self.assertEqual(tr2["terminal_state"], "EXITED")
        self.assertEqual(tr2["termination_cause"], _NC)
        self.assertEqual(tr2["candidate_slot"], _NC)
        self.assertEqual(tr2["oom_attribution"], _NC)

    def test_terminal_receipt_fail_closed_on_missing_symlink_dir_oversized_and_malformed(self):
        # 1. Missing file
        missing = read_terminal_receipt_summary(self.base / "does-not-exist.json")
        self.assertEqual(missing["evidence_grade"], _NC)
        self.assertEqual(missing["terminal_state"], _NC)
        self.assertEqual(missing["reason_code"], "missing")

        # 2. Symlink rejected (O_NOFOLLOW) — both leaf symlink and intermediate directory symlink
        real_file = self.base / "real.json"
        real_file.write_text(json.dumps({"evidence_grade": "OBSERVED", "terminal_state": "COMPLETED"}), encoding="utf-8")
        sym_file = self.base / "sym.json"
        sym_file.symlink_to(real_file)
        sym = read_terminal_receipt_summary(sym_file)
        self.assertEqual(sym["evidence_grade"], _NC)
        self.assertEqual(sym["terminal_state"], _NC)
        self.assertEqual(sym["reason_code"], "symlink_rejected")

        real_dir = self.base / "real_dir"
        real_dir.mkdir()
        (real_dir / "receipt.json").write_text(
            json.dumps({"evidence_grade": "OBSERVED", "terminal_state": "COMPLETED"}),
            encoding="utf-8",
        )
        link_dir = self.base / "link_dir"
        link_dir.symlink_to(real_dir)
        inter_sym = read_terminal_receipt_summary(link_dir / "receipt.json")
        self.assertEqual(inter_sym["evidence_grade"], _NC)
        self.assertEqual(inter_sym["terminal_state"], _NC)
        self.assertEqual(inter_sym["reason_code"], "symlink_rejected")

        # 3. Directory and FIFO rejected (S_ISREG / ENXIO non-blocking)
        sub_dir = self.base / "receipt_dir"
        sub_dir.mkdir()
        dir_res = read_terminal_receipt_summary(sub_dir)
        self.assertEqual(dir_res["evidence_grade"], _NC)
        self.assertEqual(dir_res["terminal_state"], _NC)
        self.assertEqual(dir_res["reason_code"], "not_regular_file")

        fifo_path = self.base / "receipt.fifo"
        os.mkfifo(fifo_path)
        fifo_res = read_terminal_receipt_summary(fifo_path)
        self.assertEqual(fifo_res["evidence_grade"], _NC)
        self.assertEqual(fifo_res["terminal_state"], _NC)
        self.assertEqual(fifo_res["reason_code"], "not_regular_file")

        # 4. Path traversal and NUL-byte path rejected without raising ValueError
        trav = read_terminal_receipt_summary(self.base / ".." / "real.json")
        self.assertEqual(trav["evidence_grade"], _NC)
        self.assertEqual(trav["reason_code"], "invalid_path")

        nul_res = read_terminal_receipt_summary(f"{self.base}/receipt\x00.json")
        self.assertEqual(nul_res["evidence_grade"], _NC)
        self.assertEqual(nul_res["terminal_state"], _NC)
        self.assertEqual(nul_res["reason_code"], "invalid_path")

        # 5. Oversized file rejected (> 64 KiB)
        big_file = self.base / "big.json"
        big_file.write_bytes(b"{" + b" " * 70_000 + b"}")
        big = read_terminal_receipt_summary(big_file)
        self.assertEqual(big["evidence_grade"], _NC)
        self.assertEqual(big["reason_code"], "too_large")

        # 6. Malformed JSON / invalid UTF-8 / path-like field values rejected
        bad_cases = [
            b"{not-json",
            b"\xff\xfe",
            json.dumps(["not", "a", "dict"]).encode("utf-8"),
            json.dumps({"evidence_grade": "BOGUS", "terminal_state": "COMPLETED"}).encode("utf-8"),
            json.dumps({"evidence_grade": "OBSERVED", "terminal_state": "/etc/passwd"}).encode("utf-8"),
            json.dumps({"evidence_grade": "OBSERVED", "terminal_state": "COMPLETED", "termination_cause": "err with spaces"}).encode("utf-8"),
        ]
        for idx, raw in enumerate(bad_cases):
            p = self.base / f"bad_{idx}.json"
            p.write_bytes(raw)
            res = read_terminal_receipt_summary(p)
            self.assertEqual(res["evidence_grade"], _NC, f"case {idx} must fail closed")
            self.assertEqual(res["terminal_state"], _NC, f"case {idx} must fail closed")
            self.assertEqual(res["reason_code"], "malformed", f"case {idx} reason_code")

    def test_s30_schema_clean_exit_and_oom_kill_receipts(self):
        clean_path = self.base / "s30_clean_exit.json"
        clean_path.write_text(
            json.dumps(
                {
                    "evidence_grade": "OBSERVED",
                    "terminal_state": "CLEAN_EXIT",
                    "termination_cause": "exit_0",
                    "candidate_slot": "cand@01",
                    "oom_evidence": {"attribution": "NOT_APPLICABLE"},
                }
            ),
            encoding="utf-8",
        )
        clean_res = read_terminal_receipt_summary(clean_path)
        self.assertEqual(
            clean_res,
            {
                "evidence_grade": "OBSERVED",
                "terminal_state": "CLEAN_EXIT",
                "termination_cause": "exit_0",
                "candidate_slot": "cand@01",
                "oom_attribution": "NOT_APPLICABLE",
                "reason_code": "ok",
            },
        )

        no_delta_path = self.base / "s30_no_delta.json"
        long_slot = "cand@slot:" + ("a" * 118)  # exactly 128 chars
        no_delta_path.write_text(
            json.dumps(
                {
                    "evidence_grade": "OBSERVED",
                    "terminal_state": "CLEAN_EXIT",
                    "termination_cause": "exit_0",
                    "candidate_slot": long_slot,
                    "oom_evidence": {"attribution": "NO_OOM_DELTA_OBSERVED"},
                }
            ),
            encoding="utf-8",
        )
        no_delta_res = read_terminal_receipt_summary(no_delta_path)
        self.assertEqual(no_delta_res["evidence_grade"], "OBSERVED")
        self.assertEqual(no_delta_res["candidate_slot"], long_slot)
        self.assertEqual(no_delta_res["oom_attribution"], "NO_OOM_DELTA_OBSERVED")

        oom_path = self.base / "s30_oom_kill.json"
        oom_path.write_text(
            json.dumps(
                {
                    "evidence_grade": "OBSERVED",
                    "terminal_state": "OOM_KILL",
                    "termination_cause": "sigkill_oom",
                    "candidate_slot": "cand@02",
                    "oom_evidence": {"attribution": "OOM_KILL_CORROBORATED"},
                }
            ),
            encoding="utf-8",
        )
        oom_res = read_terminal_receipt_summary(oom_path)
        self.assertEqual(
            oom_res,
            {
                "evidence_grade": "OBSERVED",
                "terminal_state": "OOM_KILL",
                "termination_cause": "sigkill_oom",
                "candidate_slot": "cand@02",
                "oom_attribution": "OOM_KILL_CORROBORATED",
                "reason_code": "ok",
            },
        )

    def test_static_ui_zero_innerhtml_zero_animations_and_renders_indicators(self):
        app_js = (REPO / "src/noema_orin/dashboard/static/app.js").read_text(encoding="utf-8")
        index_html = (REPO / "src/noema_orin/dashboard/static/index.html").read_text(encoding="utf-8")
        styles_css = (REPO / "src/noema_orin/dashboard/static/styles.css").read_text(encoding="utf-8")

        # Zero innerHTML regressions
        self.assertNotIn("innerHTML", app_js)
        self.assertNotIn("innerHTML", index_html)

        # Bounded qualification indicators wired into Planning Digest via createElement/textContent helper `el(`
        self.assertIn("buildQualificationStrip", app_js)
        self.assertIn("snap.qualification_health", app_js)
        self.assertIn("PSI KERNEL", app_js)
        self.assertIn("TERM RECEIPT", app_js)
        self.assertIn("qual-health-strip", app_js)
        # S30 non-critical OOM attributions must not be flagged as pill-crit
        self.assertIn("NOT_APPLICABLE", app_js)
        self.assertIn("NO_OOM_DELTA_OBSERVED", app_js)

        # Zero continuous CSS animations in qualification strip rules
        qual_block_match = re.search(r"/\* Qualification Health Strip.*?(?=\n/\*|\Z)", styles_css, re.S)
        # Extract the .qual-* block
        qual_rules = "\n".join(
            m.group(0) for m in re.finditer(r"(?:html\.kiosk\s+)?\.qual-[a-z0-9_.\s-]+\{[^}]*\}", styles_css)
        )
        self.assertIn(".qual-strip", qual_rules)
        self.assertNotIn("animation", qual_rules)
        self.assertNotIn("@keyframes", qual_rules)


if __name__ == "__main__":
    unittest.main()
