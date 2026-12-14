"""Vault export and the version-stamped round trip."""

import io
import zipfile

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ledger import vault
from ledger.models import Opinion, Progress


def _edit(data, work_id, old, new):
    """Return a vault zip with old replaced by new in the file for work_id."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            text = src.read(name).decode()
            if f"ml_id: {work_id}\n" in text:
                text = text.replace(old, new)
            dst.writestr(name, text)
    return out.getvalue()


class VaultTests(TestCase):
    """Export every tracked work and apply edits only against matching stamps."""

    def setUp(self):
        """One user, one game with progress and an opinion."""
        self.user = get_user_model().objects.create_user("v", password="p")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.GAME, title="Hades")
        Progress.objects.create(user=self.user, work=self.work, status="Backlog")
        Opinion.objects.create(
            user=self.user, work=self.work, rating=4, review_md="Great."
        )

    def test_export_has_every_work_and_an_index(self):
        """Each tracked work gets a file with stamps; the index lists it."""
        with zipfile.ZipFile(io.BytesIO(vault.export_vault(self.user))) as z:
            names = z.namelist()
            text = z.read(next(n for n in names if n.startswith("game/"))).decode()
        self.assertIn("index.md", names)
        self.assertIn("ml_version:", text)
        self.assertIn('status: "Backlog"', text)
        self.assertIn("Great.", text)

    def test_edit_applies_when_stamp_matches(self):
        """An edited status is applied and the stamp then moves on."""
        data = _edit(
            vault.export_vault(self.user),
            self.work.id,
            'status: "Backlog"',
            'status: "Completed"',
        )
        result = vault.import_vault(self.user, data)
        self.assertEqual(result["applied"], 1)
        self.assertEqual(Progress.objects.get().status, "Completed")

    def test_stale_file_is_a_conflict(self):
        """A file written before a later change is reported, not applied."""
        data = _edit(
            vault.export_vault(self.user),
            self.work.id,
            'status: "Backlog"',
            'status: "Dropped"',
        )
        Progress.objects.update(status="Paused")
        Progress.objects.get().save()
        result = vault.import_vault(self.user, data)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(Progress.objects.get().status, "Paused")

    def test_unchanged_and_bad_zip(self):
        """An untouched vault changes nothing; junk raises ValueError."""
        result = vault.import_vault(self.user, vault.export_vault(self.user))
        self.assertEqual((result["applied"], result["unchanged"]), (0, 1))
        with self.assertRaises(ValueError):
            vault.import_vault(self.user, b"nope")

    def test_download_view(self):
        """The settings export link serves a zip."""
        self.client.login(username="v", password="p")  # noqa: S106
        response = self.client.get(reverse("ml_export_vault"))
        self.assertEqual(response["Content-Type"], "application/zip")
