"""Slice S32 (#336): Offline PSI kernel qualification probe & fail-closed NOT_COMPUTABLE suite."""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from noema_orin.jetson_telemetry import collect_jetson_telemetry, main as telemetry_main, qualify_psi_kernel
from noema_orin.pressure_probe_fixture import Snapshot, parse_psi_lines, reduce_stalls

ROOT = Path(__file__).resolve().parents[1]
_NC = "NOT_COMPUTABLE"


def _psi_full(some_total: int, full_total: int, *, avg: str = "0.25") -> str:
    return (
        f"some avg10={avg} avg60=0.10 avg300=0.05 total={some_total}\n"
        f"full avg10=0.05 avg60=0.02 avg300=0.01 total={full_total}\n"
    )


def _psi_some_only(some_total: int, *, avg: str = "1.50") -> str:
    return f"some avg10={avg} avg60=0.50 avg300=0.20 total={some_total}\n"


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


def _populate_valid_proc(root: Path, *, with_config_gz: bool = True, config_line: str = "CONFIG_PSI=y") -> None:
    pressure = root / "pressure"
    pressure.mkdir(parents=True, exist_ok=True)
    (pressure / "cpu").write_text(_psi_some_only(500_000), encoding="utf-8")
    (pressure / "memory").write_text(_psi_full(200_000, 40_000), encoding="utf-8")
    (pressure / "io").write_text(_psi_full(120_000, 15_000), encoding="utf-8")
    if with_config_gz:
        (root / "config.gz").write_bytes(gzip.compress(f"# kernel config\n{config_line}\n".encode("utf-8")))


class S32PsiOfflineProbeTests(unittest.TestCase):
    def test_present_config_psi_y_and_all_resources_qualifies_observed(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = (Path(tmp) / "proc").resolve()
            proc.mkdir()
            _populate_valid_proc(proc)

            receipt = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(receipt["evidence_scope"], "OFFLINE_PSI_KERNEL_QUALIFICATION")
            self.assertEqual(receipt["claim_label"], "OBSERVED")
            self.assertTrue(receipt["psi_kernel_qualified"])
            self.assertEqual(receipt["config_psi"], "y")
            self.assertEqual(receipt["config_reason"], "ok")
            self.assertEqual(receipt["procfs_status"], "OBSERVED")

            cpu = receipt["resources"]["cpu"]
            self.assertEqual(cpu["status"], "OBSERVED")
            self.assertEqual(cpu["some"], {"avg10": 1.5, "avg60": 0.5, "avg300": 0.2, "total": 500_000})
            self.assertEqual(cpu["full"], _NC)

            mem = receipt["resources"]["memory"]
            self.assertEqual(mem["status"], "OBSERVED")
            self.assertEqual(mem["some"]["total"], 200_000)
            self.assertEqual(mem["full"]["total"], 40_000)

            io_res = receipt["resources"]["io"]
            self.assertEqual(io_res["status"], "OBSERVED")
            self.assertEqual(io_res["some"]["total"], 120_000)
            self.assertEqual(io_res["full"]["total"], 15_000)

    def test_cpu_with_optional_full_line_and_plain_kernel_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            proc = base / "proc"
            proc.mkdir()
            _populate_valid_proc(proc, with_config_gz=False)
            (proc / "pressure" / "cpu").write_text(_psi_full(900_000, 10_000), encoding="utf-8")
            cfg = base / "kernel.config"
            cfg.write_text("CONFIG_PSI=y\nCONFIG_PSI_DEFAULT_DISABLED=y\n", encoding="utf-8")

            receipt = qualify_psi_kernel(proc_root=proc, kernel_config_path=cfg)
            self.assertEqual(receipt["claim_label"], "OBSERVED")
            self.assertTrue(receipt["psi_kernel_qualified"])
            self.assertEqual(receipt["resources"]["cpu"]["full"]["total"], 10_000)

    def test_missing_or_disabled_kernel_config_fails_closed_to_not_computable(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            proc = base / "proc"
            proc.mkdir()
            _populate_valid_proc(proc, with_config_gz=False)

            no_cfg = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(no_cfg["claim_label"], _NC)
            self.assertFalse(no_cfg["psi_kernel_qualified"])
            self.assertEqual(no_cfg["config_psi"], _NC)
            self.assertEqual(no_cfg["config_reason"], "missing")
            self.assertEqual(no_cfg["procfs_status"], "OBSERVED")

            for disabled in ("# CONFIG_PSI is not set", "CONFIG_PSI=n"):
                with self.subTest(disabled=disabled):
                    _populate_valid_proc(proc, with_config_gz=True, config_line=disabled)
                    res = qualify_psi_kernel(proc_root=proc)
                    self.assertEqual(res["claim_label"], _NC)
                    self.assertFalse(res["psi_kernel_qualified"])
                    self.assertEqual(res["config_psi"], "n")

    def test_absent_proc_pressure_or_missing_resource_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            missing = qualify_psi_kernel(proc_root=base / "no_such_proc")
            self.assertEqual(missing["claim_label"], _NC)
            self.assertFalse(missing["psi_kernel_qualified"])
            self.assertEqual(missing["procfs_status"], _NC)
            for res in ("cpu", "memory", "io"):
                self.assertEqual(missing["resources"][res]["status"], _NC)
                self.assertEqual(missing["resources"][res]["reason"], "missing")

            proc = base / "proc"
            proc.mkdir()
            _populate_valid_proc(proc)
            (proc / "pressure" / "io").unlink()
            partial = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(partial["claim_label"], _NC)
            self.assertFalse(partial["psi_kernel_qualified"])
            self.assertEqual(partial["procfs_status"], _NC)
            self.assertEqual(partial["resources"]["cpu"]["status"], "OBSERVED")
            self.assertEqual(partial["resources"]["memory"]["status"], "OBSERVED")
            self.assertEqual(partial["resources"]["io"]["status"], _NC)
            self.assertEqual(partial["resources"]["io"]["reason"], "missing")

    def test_symlink_rejection_across_proc_root_pressure_dir_resources_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            real_proc = base / "real_proc"
            real_proc.mkdir()
            _populate_valid_proc(real_proc)

            # 1. Symlinked proc_root
            sym_proc = base / "sym_proc"
            sym_proc.symlink_to(real_proc, target_is_directory=True)
            r1 = qualify_psi_kernel(proc_root=sym_proc)
            self.assertEqual(r1["claim_label"], _NC)
            self.assertFalse(r1["psi_kernel_qualified"])
            self.assertEqual(r1["config_psi"], _NC)
            for name in ("cpu", "memory", "io"):
                self.assertEqual(r1["resources"][name]["status"], _NC)
                self.assertEqual(r1["resources"][name]["reason"], "symlink_rejected")

            # 2. Symlinked pressure dir inside real proc_root
            proc2 = base / "proc2"
            proc2.mkdir()
            (proc2 / "config.gz").write_bytes((real_proc / "config.gz").read_bytes())
            (proc2 / "pressure").symlink_to(real_proc / "pressure", target_is_directory=True)
            r2 = qualify_psi_kernel(proc_root=proc2)
            self.assertEqual(r2["claim_label"], _NC)
            self.assertEqual(r2["config_psi"], "y")
            for name in ("cpu", "memory", "io"):
                self.assertEqual(r2["resources"][name]["status"], _NC)
                self.assertEqual(r2["resources"][name]["reason"], "symlink_rejected")

            # 3. Symlinked individual resource (including dangling symlink)
            for victim in ("cpu", "memory", "io"):
                with self.subTest(victim=victim):
                    proc3 = base / f"proc3_{victim}"
                    proc3.mkdir()
                    _populate_valid_proc(proc3)
                    target = real_proc / "pressure" / victim
                    (proc3 / "pressure" / victim).unlink()
                    (proc3 / "pressure" / victim).symlink_to(target)
                    r3 = qualify_psi_kernel(proc_root=proc3)
                    self.assertEqual(r3["claim_label"], _NC)
                    self.assertFalse(r3["psi_kernel_qualified"])
                    self.assertEqual(r3["resources"][victim]["status"], _NC)
                    self.assertEqual(r3["resources"][victim]["reason"], "symlink_rejected")

            # 4. Symlinked config.gz & symlinked kernel_config_path / parent
            proc4 = base / "proc4"
            proc4.mkdir()
            _populate_valid_proc(proc4, with_config_gz=False)
            (proc4 / "config.gz").symlink_to(real_proc / "config.gz")
            r4 = qualify_psi_kernel(proc_root=proc4)
            self.assertEqual(r4["claim_label"], _NC)
            self.assertEqual(r4["config_psi"], _NC)
            self.assertEqual(r4["config_reason"], "symlink_rejected")

            sym_dir = base / "sym_cfg_dir"
            sym_dir.symlink_to(real_proc, target_is_directory=True)
            r5 = qualify_psi_kernel(proc_root=real_proc, kernel_config_path=sym_dir / "config.gz")
            self.assertEqual(r5["claim_label"], _NC)
            self.assertEqual(r5["config_psi"], _NC)
            self.assertEqual(r5["config_reason"], "symlink_rejected")

            # 5. Symlinked intermediate ancestor component in proc_root & kernel_config_path
            nested_parent = base / "nested_parent"
            nested_proc = nested_parent / "proc"
            nested_proc.mkdir(parents=True)
            _populate_valid_proc(nested_proc)
            nested_cfg_dir = nested_parent / "cfg_sub"
            nested_cfg_dir.mkdir()
            (nested_cfg_dir / "kernel.config").write_text("CONFIG_PSI=y\n", encoding="utf-8")

            # Direct non-symlink nested paths qualify
            r_nested_ok = qualify_psi_kernel(
                proc_root=nested_proc,
                kernel_config_path=nested_cfg_dir / "kernel.config",
            )
            self.assertEqual(r_nested_ok["claim_label"], "OBSERVED")
            self.assertTrue(r_nested_ok["psi_kernel_qualified"])

            # Symlinked intermediate ancestor in proc_root fails closed
            sym_ancestor = base / "sym_ancestor"
            sym_ancestor.symlink_to(nested_parent, target_is_directory=True)
            r6 = qualify_psi_kernel(proc_root=sym_ancestor / "proc")
            self.assertEqual(r6["claim_label"], _NC)
            self.assertFalse(r6["psi_kernel_qualified"])
            self.assertEqual(r6["config_psi"], _NC)
            for name in ("cpu", "memory", "io"):
                self.assertEqual(r6["resources"][name]["status"], _NC)
                self.assertEqual(r6["resources"][name]["reason"], "symlink_rejected")

            # Symlinked intermediate ancestor in kernel_config_path fails closed
            r7 = qualify_psi_kernel(
                proc_root=real_proc,
                kernel_config_path=sym_ancestor / "cfg_sub" / "kernel.config",
            )
            self.assertEqual(r7["claim_label"], _NC)
            self.assertFalse(r7["psi_kernel_qualified"])
            self.assertEqual(r7["config_psi"], _NC)
            self.assertEqual(r7["config_reason"], "symlink_rejected")

    def test_permission_denied_non_regular_file_and_oversized_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            proc = base / "proc"
            proc.mkdir()
            _populate_valid_proc(proc)

            # FIFO instead of regular file fails closed without hanging
            (proc / "pressure" / "io").unlink()
            os.mkfifo(proc / "pressure" / "io")
            r_fifo = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_fifo["claim_label"], _NC)
            self.assertEqual(r_fifo["resources"]["io"]["status"], _NC)
            self.assertEqual(r_fifo["resources"]["io"]["reason"], "not_regular_file")

            # Directory instead of regular file fails closed
            (proc / "pressure" / "io").unlink()
            (proc / "pressure" / "io").mkdir()
            r_dir = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_dir["resources"]["io"]["status"], _NC)
            self.assertEqual(r_dir["resources"]["io"]["reason"], "not_regular_file")

            # Oversized pressure file fails closed
            (proc / "pressure" / "io").rmdir()
            (proc / "pressure" / "io").write_text("x" * 5000, encoding="utf-8")
            r_big = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_big["resources"]["io"]["status"], _NC)
            self.assertEqual(r_big["resources"]["io"]["reason"], "too_large")

            # Permission denied via real chmod (non-root) and via probe exception
            if os.geteuid() != 0:
                (proc / "pressure" / "io").write_text(_psi_full(120_000, 15_000), encoding="utf-8")
                (proc / "pressure" / "memory").chmod(0o000)
                try:
                    r_perm = qualify_psi_kernel(proc_root=proc)
                    self.assertEqual(r_perm["claim_label"], _NC)
                    self.assertEqual(r_perm["resources"]["memory"]["status"], _NC)
                    self.assertEqual(r_perm["resources"]["memory"]["reason"], "permission_denied")
                finally:
                    (proc / "pressure" / "memory").chmod(0o644)

            probe_perm = _FakeProbe({
                "/proc/pressure/cpu": _psi_some_only(100),
                "/proc/pressure/memory": PermissionError("denied"),
                "/proc/pressure/io": OSError("io err"),
                "/proc/config": "CONFIG_PSI=y\n",
            })
            r_probe_perm = qualify_psi_kernel(probe=probe_perm)
            self.assertEqual(r_probe_perm["claim_label"], _NC)
            self.assertEqual(r_probe_perm["resources"]["memory"]["reason"], "permission_denied")
            self.assertEqual(r_probe_perm["resources"]["io"]["reason"], "unreadable")

    def test_malformed_negative_nan_inf_and_invalid_totals_fail_closed(self):
        bad_payloads = [
            "",
            "not psi data",
            "some avg10=-1.00 avg60=0.00 avg300=0.00 total=100\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=10\n",
            "some avg10=NaN avg60=0.00 avg300=0.00 total=100\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=10\n",
            "some avg10=nan avg60=0.00 avg300=0.00 total=100\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=10\n",
            "some avg10=inf avg60=0.00 avg300=0.00 total=100\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=10\n",
            "some avg10=100.01 avg60=0.00 avg300=0.00 total=100\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=10\n",
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=-5\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=NaN\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            f"some avg10=0.00 avg60=0.00 avg300=0.00 total={2**64}\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=10\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=20\n",
            "some avg10=0.10 avg60=0.50 avg300=0.50 total=100\nfull avg10=0.20 avg60=0.10 avg300=0.10 total=50\n",
            "some avg10=0.50 avg60=0.10 avg300=0.50 total=100\nfull avg10=0.10 avg60=0.20 avg300=0.10 total=50\n",
            "some avg10=0.50 avg60=0.50 avg300=0.10 total=100\nfull avg10=0.10 avg60=0.10 avg300=0.20 total=50\n",
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=10\n",  # missing full for memory/io
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=10\r\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=5\r\n",
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=10\x00\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=5\n",
        ]
        for bad in bad_payloads:
            with self.subTest(bad=bad):
                self.assertIsNone(parse_psi_lines(bad, require_full=True))
                probe = _FakeProbe({
                    "/proc/pressure/cpu": _psi_some_only(100),
                    "/proc/pressure/memory": bad,
                    "/proc/pressure/io": _psi_full(100, 10),
                    "/proc/config": "CONFIG_PSI=y\n",
                })
                r = qualify_psi_kernel(probe=probe)
                self.assertEqual(r["claim_label"], _NC)
                self.assertFalse(r["psi_kernel_qualified"])
                self.assertEqual(r["resources"]["memory"]["status"], _NC)
                self.assertEqual(r["resources"]["memory"]["some"], _NC)
                self.assertEqual(r["resources"]["memory"]["full"], _NC)

                # Existing interval telemetry collector also fails closed to UNKNOWN / NOT_COMPUTABLE
                first = Snapshot("boot-1", 1_000_000, _psi_full(10, 0))
                last = Snapshot("boot-1", 2_000_000, bad)
                self.assertEqual(
                    reduce_stalls(first, last, boot="boot-1", now_us=2_500_000, max_age_us=5_000_000, max_interval_us=10_000_000).status,
                    "UNKNOWN",
                )
                sample = collect_jetson_telemetry(probe=probe, include_psi=True, psi_first=first, psi_boot="boot-1", psi_now_us=2_500_000)
                self.assertEqual(sample["psi_status"], "UNKNOWN")
                self.assertEqual(sample["psi_some_pct"], _NC)
                self.assertEqual(sample["psi_full_pct"], _NC)

        # cpu-specific invalid payloads (missing some, negative, NaN, full avg > some avg)
        for bad_cpu in (
            "",
            "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            "some avg10=-0.01 avg60=0.00 avg300=0.00 total=0\n",
            "some avg10=0.10 avg60=0.10 avg300=0.10 total=100\nfull avg10=0.11 avg60=0.10 avg300=0.10 total=50\n",
        ):
            self.assertIsNone(parse_psi_lines(bad_cpu, require_full=False))

        # Exact equality full == some across all avg windows & total is valid
        equal_psi = (
            "some avg10=1.25 avg60=0.50 avg300=0.25 total=100\n"
            "full avg10=1.25 avg60=0.50 avg300=0.25 total=100\n"
        )
        self.assertIsNotNone(parse_psi_lines(equal_psi, require_full=True))

        # Corrupt gzip, trailing garbage, concatenated conflicting/oversized gzip & conflicting config lines fail closed
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp).resolve() / "proc"
            proc.mkdir()
            _populate_valid_proc(proc)
            (proc / "config.gz").write_bytes(b"\x1f\x8b\x08\x00corrupt")
            r_bad_gz = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_bad_gz["config_psi"], _NC)
            self.assertEqual(r_bad_gz["config_reason"], "malformed")
            self.assertFalse(r_bad_gz["psi_kernel_qualified"])

            (proc / "config.gz").write_bytes(gzip.compress(b"CONFIG_PSI=y\n# CONFIG_PSI is not set\n"))
            r_conflict = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_conflict["config_psi"], _NC)
            self.assertEqual(r_conflict["config_reason"], "malformed")
            self.assertFalse(r_conflict["psi_kernel_qualified"])

            # Concatenated gzip members with conflicting CONFIG_PSI values fail closed
            (proc / "config.gz").write_bytes(
                gzip.compress(b"CONFIG_PSI=y\n") + gzip.compress(b"CONFIG_PSI=n\n")
            )
            r_concat_conflict = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_concat_conflict["claim_label"], _NC)
            self.assertEqual(r_concat_conflict["config_psi"], _NC)
            self.assertEqual(r_concat_conflict["config_reason"], "malformed")
            self.assertFalse(r_concat_conflict["psi_kernel_qualified"])

            # Valid gzip member followed by trailing corrupt or truncated bytes fails closed
            for trailing in (b"trailing_corrupt_bytes", b"\x00", b"\x1f"):
                with self.subTest(trailing=trailing):
                    (proc / "config.gz").write_bytes(gzip.compress(b"CONFIG_PSI=y\n") + trailing)
                    r_trailing = qualify_psi_kernel(proc_root=proc)
                    self.assertEqual(r_trailing["claim_label"], _NC)
                    self.assertEqual(r_trailing["config_psi"], _NC)
                    self.assertEqual(r_trailing["config_reason"], "malformed")
                    self.assertFalse(r_trailing["psi_kernel_qualified"])

            # Valid concatenated gzip members within aggregate limit qualify as OBSERVED
            (proc / "config.gz").write_bytes(
                gzip.compress(b"# kernel config part 1\n") + gzip.compress(b"CONFIG_PSI=y\n")
            )
            r_concat_ok = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_concat_ok["claim_label"], "OBSERVED")
            self.assertEqual(r_concat_ok["config_psi"], "y")
            self.assertEqual(r_concat_ok["config_reason"], "ok")
            self.assertTrue(r_concat_ok["psi_kernel_qualified"])

            # Concatenated gzip members exceeding aggregate uncompressed limit fail closed as too_large
            half_plus = b"#" * (1024 * 1024 + 512) + b"\n"
            (proc / "config.gz").write_bytes(
                gzip.compress(b"CONFIG_PSI=y\n" + half_plus) + gzip.compress(half_plus)
            )
            r_concat_big = qualify_psi_kernel(proc_root=proc)
            self.assertEqual(r_concat_big["claim_label"], _NC)
            self.assertEqual(r_concat_big["config_psi"], _NC)
            self.assertEqual(r_concat_big["config_reason"], "too_large")
            self.assertFalse(r_concat_big["psi_kernel_qualified"])

    def test_cli_and_receipt_emit_zero_secrets_or_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            secret_dir = base / "secret_token_bearer_host_dir"
            secret_dir.mkdir()
            proc = secret_dir / "proc"
            proc.mkdir()
            _populate_valid_proc(proc)

            # In-process main() check
            self.assertEqual(telemetry_main(["--proc-root", str(proc)]), 0)

            # Subprocess CLI observed & fail-closed receipts
            p_ok = subprocess.run(
                [sys.executable, "-m", "noema_orin.jetson_telemetry", "--proc-root", str(proc)],
                capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src")}, timeout=10,
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stderr)
            doc_ok = json.loads(p_ok.stdout)
            self.assertEqual(doc_ok["claim_label"], "OBSERVED")
            self.assertTrue(doc_ok["psi_kernel_qualified"])
            self.assertEqual(set(doc_ok.keys()), {
                "source_sha", "evidence_scope", "claim_label", "psi_kernel_qualified",
                "config_psi", "config_reason", "procfs_status", "resources",
            })
            dumped_ok = p_ok.stdout.lower()
            for forbidden in ("secret_token", "bearer", "password", "authorization", "hostname", str(base).lower()):
                self.assertNotIn(forbidden, dumped_ok)

            # Malformed file containing a decoy secret must NOT echo file contents into receipt
            (proc / "pressure" / "memory").write_text("Authorization: Bearer TOP_SECRET_KEY_123\n", encoding="utf-8")
            p_bad = subprocess.run(
                [sys.executable, "-m", "noema_orin.jetson_telemetry", "--proc-root", str(proc)],
                capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src")}, timeout=10,
            )
            self.assertEqual(p_bad.returncode, 0, p_bad.stderr)
            doc_bad = json.loads(p_bad.stdout)
            self.assertEqual(doc_bad["claim_label"], _NC)
            self.assertEqual(doc_bad["resources"]["memory"]["status"], _NC)
            self.assertEqual(doc_bad["resources"]["memory"]["reason"], "malformed")
            self.assertNotIn("TOP_SECRET_KEY_123", p_bad.stdout)
            self.assertNotIn("Bearer", p_bad.stdout)


def test_pytest_tmp_path_passes_and_symlink_ancestor_fails_closed(tmp_path: Path) -> None:
    proc = tmp_path / "proc"
    proc.mkdir()
    _populate_valid_proc(proc)
    ok = qualify_psi_kernel(proc_root=proc)
    assert ok["claim_label"] == "OBSERVED"
    assert ok["psi_kernel_qualified"] is True

    link_parent = tmp_path / "link"
    link_parent.symlink_to(tmp_path, target_is_directory=True)
    bad = qualify_psi_kernel(proc_root=link_parent / "proc")
    assert bad["claim_label"] == _NC
    assert bad["psi_kernel_qualified"] is False
    for name in ("cpu", "memory", "io"):
        assert bad["resources"][name]["status"] == _NC
        assert bad["resources"][name]["reason"] == "symlink_rejected"


if __name__ == "__main__":
    unittest.main()
