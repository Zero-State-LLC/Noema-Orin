import sqlite3
import unittest
import tempfile
from pathlib import Path
from noema_orin.admission import SQLiteAdmission


class BootDomainTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')

    def tearDown(self):
        self.db.close()

    def gate(self, domain, now=100):
        return SQLiteAdmission(self.db, scope='world.profile', boot_domain=domain,
                               require_boot_domain=True, clock=lambda: now)

    def test_reboot_mismatch_does_not_expire_or_modify_rows(self):
        first = self.gate('boot-a').acquire('inference', 'a', 'r', pressure=0)
        self.assertTrue(first.granted)
        before = self.db.execute('SELECT * FROM orin_admission_v1').fetchall()
        self.assertEqual(self.gate('boot-b', 10000).acquire('inference', 'b', 'r', pressure=0).reason,
                         'boot_domain_mismatch')
        self.assertEqual(before, self.db.execute('SELECT * FROM orin_admission_v1').fetchall())

    def test_unknown_legacy_rows_are_not_adopted(self):
        old = SQLiteAdmission(self.db, scope='world.profile', clock=lambda: 100)
        self.assertTrue(old.acquire('inference', 'a', 'r', pressure=0).granted)
        self.assertEqual(self.gate('boot-a').acquire('inference', 'b', 'r', pressure=0).reason,
                         'boot_domain_unknown')

    def test_strict_requires_domain_and_version_is_strict(self):
        gate = self.gate(None)
        self.assertEqual(gate.acquire('inference', 'a', 'r', pressure=0).reason, 'boot_domain_unknown')
        gate = self.gate('boot-a')
        self.assertTrue(gate.acquire('inference', 'a', 'r', pressure=0).granted)
        self.db.execute('UPDATE orin_admission_epoch_v1 SET version=2')
        self.db.commit()
        self.assertEqual(self.gate('boot-a').acquire('inference', 'b', 'r', pressure=0).reason,
                         'boot_domain_unknown')

    def test_disk_restart_domain_and_opaque_token_are_not_authority(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.sqlite'
            db = sqlite3.connect(path)
            a = SQLiteAdmission(db, scope='a', boot_domain='boot-a', require_boot_domain=True,
                                clock=lambda: 100)
            lease = a.acquire('inference', 'owner', 'request', pressure=0).lease
            db.close()
            db = sqlite3.connect(path)
            try:
                b = SQLiteAdmission(db, scope='a', boot_domain='boot-b', require_boot_domain=True,
                                    clock=lambda: 1)
                self.assertFalse(b.release(lease))
                self.assertFalse(b.cancel('inference', 'owner', 'request'))
                self.assertEqual(b.telemetry()['status'], 'NOT_COMPUTABLE')
                self.assertEqual(b.acquire('inference', 'owner', 'request', pressure=0).reason,
                                 'boot_domain_mismatch')
                self.assertEqual(db.execute('SELECT count(*) FROM orin_admission_v1').fetchone()[0], 1)
                legacy = SQLiteAdmission(db, scope='another-scope')
                self.assertEqual(legacy.acquire('inference', 'other', 'r', pressure=0).reason,
                                 'boot_domain_unknown')
            finally:
                db.close()

    def test_provider_changes_and_transaction_busy_abstain(self):
        domain = ['boot-a']
        gate = SQLiteAdmission(self.db, scope='a', require_boot_domain=True,
                               boot_domain_provider=lambda: domain[0], clock=lambda: 10)
        first = gate.acquire('inference', 'a', 'r', pressure=0)
        self.assertTrue(first.granted)
        domain[0] = 'boot-b'
        self.assertFalse(gate.release(first.lease))
        self.assertEqual(gate.acquire('inference', 'b', 'r', pressure=0).reason, 'boot_domain_mismatch')
        self.db.execute('BEGIN')
        self.assertEqual(gate.telemetry()['status'], 'NOT_COMPUTABLE')
        self.db.rollback()

    def test_provider_failure_and_unrelated_tables_preserved(self):
        self.db.execute('CREATE TABLE private_data (value TEXT)')
        self.db.execute("INSERT INTO private_data VALUES ('unchanged')")
        self.db.commit()
        def broken():
            raise OSError('unknown')
        gate = SQLiteAdmission(self.db, scope='world.profile', require_boot_domain=True,
                               boot_domain_provider=broken)
        self.assertFalse(gate.acquire('inference', 'a', 'r', pressure=0).granted)
        self.assertEqual(self.db.execute('SELECT * FROM private_data').fetchall(), [('unchanged',)])
