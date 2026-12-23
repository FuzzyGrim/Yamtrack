import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from ledger import backup, crypto, policy


@override_settings(ML_BACKUP_PASSPHRASE="correct horse")  # noqa: S106
class EncryptedBackupTests(TestCase):
    """Encrypted and uploaded backups."""

    def setUp(self):
        """Create a user and a folder."""
        get_user_model().objects.create_user("e", password="p")  # noqa: S106
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.where = Path(self.tmp.name)
        self.job = {
            "name": "sealed",
            "where": str(self.where),
            "what": ["exports"],
            "encrypt": True,
            "keep": 1,
        }

    def test_round_trip_and_damage(self):
        """Several chunks come back; a cut file or wrong passphrase fails."""
        plain, sealed, back = (self.where / n for n in ("p", "s", "b"))
        plain.write_bytes(b"x" * (crypto.CHUNK * 2 + 5))
        crypto.encrypt_file(plain, sealed, "pass")
        crypto.decrypt_file(sealed, back, "pass")
        self.assertEqual(back.read_bytes(), plain.read_bytes())
        with self.assertRaises(ValueError):
            crypto.decrypt_file(sealed, back, "other")
        data = sealed.read_bytes()
        first = len(crypto.MAGIC) + 23 + 4 + crypto.CHUNK + crypto.TAG
        sealed.write_bytes(data[:first])
        with self.assertRaises(ValueError):
            crypto.decrypt_file(sealed, back, "pass")

    def test_encrypted_job(self):
        """No plain zip stays behind, the restore test passes and restore works."""
        run = policy.run_job(self.job)
        self.assertTrue(run.ok, run.detail)
        self.assertTrue(run.path.endswith(".zip.enc"))
        self.assertEqual(list(self.where.glob("*.zip")), [])
        backup.restore_user_export(run.path, "e")

    def test_upload(self):
        """The file and checksum are PUT and the size is checked."""
        job = {**self.job, "upload_url": "https://dav.example.org/b/"}
        with (
            mock.patch.object(policy.requests, "put") as put,
            mock.patch.object(policy.requests, "head") as head,
        ):
            put.return_value.status_code = 201
            head.side_effect = lambda *_a, **_k: mock.Mock(
                headers={
                    "Content-Length": str(next(self.where.glob("*.enc")).stat().st_size)
                }
            )
            run = policy.run_job(job)
        self.assertTrue(run.ok, run.detail)
        self.assertEqual(put.call_count, 2)

    def test_upload_needs_encryption(self):
        """A policy that would send plain data away is refused."""
        policy_file = self.where / "policy.toml"
        policy_file.write_text(
            '[[job]]\nname = "a"\nwhere = "/tmp/a"\nupload_url = "https://x"\n'
        )
        with self.assertRaises(ValueError):
            policy.load_jobs(policy_file)
