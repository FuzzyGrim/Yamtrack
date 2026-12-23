import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from plugins import install


@override_settings(ML_PLUGIN_CATALOGUE="https://example.org/plugins.json")
class CatalogueTests(TestCase):
    """The catalogue is read on demand and only safe rows are offered."""

    def test_browse_lists_only_https_plugins(self):
        """Browse lists only https plugins."""
        self.client.force_login(
            get_user_model().objects.create_user(
                username="u",
                password="p",  # noqa: S106
            )
        )
        listed = json.dumps(
            [
                {"id": "good", "name": "Good one", "url": "https://x/p.zip"},
                {"id": "bad", "name": "Bad one", "url": "http://x/p.zip"},
                "junk",
            ]
        ).encode()

        with mock.patch.object(install, "download", return_value=listed) as get:
            self.client.get(reverse("ml_plugins"))
            get.assert_not_called()
            page = self.client.get(reverse("ml_plugins") + "?browse=1")

        self.assertContains(page, "Good one")
        self.assertNotContains(page, "Bad one")
