import json

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ownership import heroic


class HeroicTests(TestCase):
    """Heroic caches and the live legendary run."""

    def test_parse_heroic_cache(self):
        """Runner picks the store; games without a title are skipped."""
        text = json.dumps(
            {
                "library": [
                    {"app_name": "A", "title": "Hades", "runner": "legendary"},
                    {"app_name": "B", "title": "Witcher", "runner": "gog"},
                    {"app_name": "C", "title": "", "runner": "nile"},
                ]
            }
        )
        rows = heroic.parse_heroic(text)
        self.assertEqual([r["store"] for r in rows], ["epic", "gog"])
        gog = json.dumps({"games": [{"app_name": "D", "title": "G", "runner": "gog"}]})
        self.assertEqual([r["store"] for r in heroic.parse_heroic(gog)], ["gog"])

    def test_upload_and_missing_legendary(self):
        """The import page takes a heroic file; the live run explains a missing tool."""
        get_user_model().objects.create_user("h", password="p")  # noqa: S106
        self.client.login(username="h", password="p")  # noqa: S106
        with override_settings(ML_LEGENDARY_CMD="no-such-legendary-xyz"):
            reply = self.client.post(
                reverse("ml_import_library"),
                {"format": "legendary-live"},
                follow=True,
            )
        self.assertContains(reply, "not installed")
        self.assertIn(
            "heroic", self.client.get(reverse("ml_import_library")).content.decode()
        )
