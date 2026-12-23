from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from app.providers import services

DOWN = requests.exceptions.ConnectionError("down")


class OutageTests(TestCase):
    """A provider that cannot be reached is a notice, not a crash."""

    def setUp(self):
        """Create the fixtures."""
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(self.user)

    def test_preferences_opens_and_keeps_the_region(self):
        """Preferences opens and keeps the region."""
        self.user.watch_provider_region = "HU"
        self.user.save(update_fields=["watch_provider_region"])

        with patch.object(services, "api_request", side_effect=DOWN):
            self.assertEqual(self.client.get(reverse("preferences")).status_code, 200)
            self.client.post(reverse("preferences"), {})

        self.user.refresh_from_db()
        self.assertEqual(self.user.watch_provider_region, "HU")

    def test_search_shows_a_notice(self):
        """Search shows a notice."""
        with patch.object(services, "search", side_effect=DOWN):
            response = self.client.get(
                reverse("search"), {"q": "x", "media_type": "movie"}
            )

        self.assertContains(response, "No search provider could be reached")
