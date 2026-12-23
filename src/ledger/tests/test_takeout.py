"""Google Takeout watch history import."""

import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from ledger.models import Experience, Progress


class TakeoutTests(TestCase):
    """Watches are logged once and junk rows are skipped."""

    def test_import_is_idempotent(self):
        """The same file twice adds nothing the second time."""
        user = get_user_model().objects.create_user("t", password="x")  # noqa: S106
        self.client.force_login(user)
        rows = [
            {
                "title": "Watched A clip",
                "titleUrl": "https://www.youtube.com/watch?v=abcdefghijk",
                "time": "2026-01-02T10:00:00.000Z",
                "subtitles": [{"name": "Chan", "url": "https://youtube.com/c/x"}],
            },
            {"title": "Visited an advert", "time": "2026-01-02T10:00:00Z"},
            "junk",
        ]
        for _ in range(2):
            upload = SimpleUploadedFile("h.json", json.dumps(rows).encode())
            self.client.post(reverse("ml_watch_history"), {"file": upload})
        self.assertEqual(Experience.objects.get().work.title, "A clip")
        self.assertEqual(Progress.objects.get().status, "Completed")
        page = self.client.get(reverse("ml_videos"))
        self.assertContains(page, "A clip")
        bad = SimpleUploadedFile("h.json", b"nope")
        resp = self.client.post(reverse("ml_watch_history"), {"file": bad}, follow=True)
        self.assertContains(resp, "Not a JSON file")
