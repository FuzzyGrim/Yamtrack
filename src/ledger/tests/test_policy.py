"""Backup policy jobs, checksum, restore test and the settings button."""

import tempfile
import zipfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger import policy
from ledger.models import BackupRun


class PolicyTests(TestCase):
    """A job writes, checksums and read-tests a backup; a damaged one fails."""

    def setUp(self):
        """Make a superuser and a temp directory."""
        self.user = get_user_model().objects.create_superuser("b", password="p")  # noqa: S106
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _job(self, **extra):
        return {
            "name": "nightly",
            "where": self.tmp.name,
            "what": ["exports", "vault"],
            **extra,
        }

    def test_run_job_verifies(self):
        """The run is stored ok and verified, with a checksum file beside it."""
        run = policy.run_job(self._job())
        self.assertTrue(run.ok and run.verified, run.detail)
        self.assertTrue(Path(run.path + ".sha256").exists())

    def test_damaged_backup_fails_the_test(self):
        """Changing a byte breaks the checksum and the test says so."""
        run = policy.run_job(self._job())
        with Path(run.path).open("ab") as handle:
            handle.write(b"x")
        ok, detail = policy.restore_test(run.path)
        self.assertFalse(ok)
        self.assertIn("checksum", detail)

    def test_require_mountpoint_refuses(self):
        """A plain directory is refused when a mount is required."""
        run = policy.run_job(self._job(require_mountpoint=True))
        self.assertFalse(run.ok)
        self.assertIn("mount", run.detail)

    def test_due_logic(self):
        """A job with a recent good run is skipped."""
        job = self._job()
        self.assertEqual(len(policy.run_due([job])), 1)
        self.assertEqual(len(policy.run_due([job])), 0)

    def test_policy_file_and_bad_job(self):
        """A TOML policy loads; an unknown part is rejected."""
        good = Path(self.tmp.name) / "p.toml"
        good.write_text('[[job]]\nname="a"\nwhere="/x"\nwhat=["db"]\n')
        self.assertEqual(policy.load_jobs(good)[0]["name"], "a")
        good.write_text('[[job]]\nname="a"\nwhere="/x"\nwhat=["nope"]\n')
        with self.assertRaises(ValueError):
            policy.load_jobs(good)

    def test_settings_button_and_database_member(self):
        """Back up now from Advanced stores a run whose database passes."""
        self.client.login(username="b", password="p")  # noqa: S106
        with override_settings(ML_BACKUP_DIR=self.tmp.name, ML_BACKUP_POLICY=""):
            self.client.post(reverse("ml_backups"), {"action": "run"})
            self.client.post(reverse("ml_backups"), {"action": "test"})
        self.assertTrue(BackupRun.objects.get().ok)
        with zipfile.ZipFile(BackupRun.objects.get().path) as z:
            self.assertIn("export/b.jsonl", z.namelist())
