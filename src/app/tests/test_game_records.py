"""Game data records and the Markdown filter."""

import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from app.models import GameRecord, Item, MediaTypes, Sources
from app.templatetags.app_tags import md
from users.models import User


class MarkdownTests(TestCase):
    """The small renderer escapes first and formats after."""

    def test_formats_and_escapes(self):
        """Bold, lists and headings work; raw HTML does not."""
        out = md("**Progress**: done\n- a\n- b\n<script>x</script>")
        self.assertIn("<strong>Progress</strong>", out)
        self.assertIn("<li>a</li>", out)
        self.assertNotIn("<script>", out)


class GameRecordTests(TestCase):
    """Records are owner-only and editable."""

    def setUp(self):
        """Create a user, a game and log in."""
        self.user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.GAME.value,
            title="Warframe",
        )
        self.client.login(username="joy", password="x")  # noqa: S106

    def test_add_edit_delete(self):
        """A system record gets default fields and can be saved and deleted."""
        self.client.post(reverse("game_record_add", args=[self.item.id, "system"]))
        rec = GameRecord.objects.get()
        self.assertEqual(rec.fields[0][0], "CPU")
        self.client.post(
            reverse("game_record", args=[rec.pk]),
            {"title": "PC", "text": "**ok**", "fname": ["CPU"], "fvalue": ["i5"]},
        )
        rec.refresh_from_db()
        self.assertEqual(rec.fields, [["CPU", "i5"]])
        self.client.delete(reverse("game_record", args=[rec.pk]))
        self.assertEqual(GameRecord.objects.count(), 0)

    def test_import_json_makes_account_record(self):
        """A Warframe export becomes an account record."""
        data = {
            "Results": [
                {"DisplayName": "Joy", "PlayerLevel": 13, "Stats": {"Rank": 11}}
            ]
        }
        up = SimpleUploadedFile("wf.json", json.dumps(data).encode())
        self.client.post(
            reverse("game_record_import", args=[self.item.id]), {"file": up}
        )
        rec = GameRecord.objects.get()
        self.assertEqual(rec.kind, "account")
        self.assertIn(["Mastery rank", "11"], rec.fields)
