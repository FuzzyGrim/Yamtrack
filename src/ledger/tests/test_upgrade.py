"""Status endpoint, upgrade check and chunked export."""

import json
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ledger import jsonl_export, upgrade
from ledger.models import BackupRun, Progress


class UpgradeTests(TestCase):
    """Backup state drives the report; big libraries export in chunks."""

    def test_status_is_public_and_shows_backup_state(self):
        """No login needed; no backup yet reads none, then a good one reads ok."""
        body = self.client.get(reverse("ml_status")).json()
        self.assertEqual((body["backup"], body["migrations_pending"]), ("none", 0))
        self.assertEqual(
            set(body["integrations"]),
            {"navidrome", "jellyfin", "lastfm", "listenbrainz"},
        )
        self.assertFalse(any(body["integrations"].values()))
        BackupRun.objects.create(job="a", ok=True)
        self.assertEqual(upgrade.backup_state(), "ok")
        BackupRun.objects.create(job="a", ok=False)
        self.assertEqual(upgrade.backup_state(), "failed")

    def test_upgrade_check_prints_report(self):
        """With nothing pending the command passes."""
        out = StringIO()
        call_command("upgrade_check", stdout=out)
        self.assertEqual(json.loads(out.getvalue())["pending"], [])

    def test_upgrade_check_fails_without_backup_when_pending(self):
        """Pending migrations and no good backup is an error."""
        with (
            mock.patch.object(upgrade, "pending_migrations", return_value=["x.1"]),
            self.assertRaises(CommandError),
        ):
            call_command("upgrade_check", stdout=StringIO())

    def test_export_in_chunks(self):
        """A tiny chunk size still exports every work once."""
        user = get_user_model().objects.create_user("c", password="p")  # noqa: S106
        for i in range(5):
            w = Work.objects.create(kind=Kind.GAME, title=f"G{i}")
            Progress.objects.create(user=user, work=w, status="Backlog")
        with mock.patch.object(jsonl_export, "CHUNK", 2):
            lines = list(jsonl_export.export_jsonl(user))
        self.assertEqual(sum('"type": "work"' in x for x in lines), 5)
