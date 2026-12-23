"""Regressions for layout bugs seen on real data."""

from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

CSS = Path(settings.BASE_DIR) / "static" / "css"


class StylesheetTests(SimpleTestCase):
    """The stylesheets ship the rules the pages rely on."""

    def test_built_stylesheet_has_the_classes_the_templates_use(self):
        """Check the clock classes are in the built file."""
        # a stale build hung the listening clock from the top
        built = (CSS / "main.css").read_text()
        for name in (".items-end", ".h-24", ".rounded-t"):
            self.assertIn(name, built)

    def test_cards_hold_long_fields_and_saves_keep_the_scroll(self):
        """Check the overflow and scroll rules."""
        own = (CSS / "medialedger.css").read_text()
        self.assertIn("minmax(min(13rem, 100%), 1fr)", own)
        self.assertIn("overflow-anchor: none", own)


class SettingsSearchTests(TestCase):
    """The settings search has a page to read."""

    def test_settings_pages_can_be_indexed(self):
        """Check the wrapper and the component are rendered."""
        user = get_user_model().objects.create_user(username="u", password="12345")  # noqa: S106
        self.client.force_login(user)
        response = self.client.get(reverse("preferences"))
        self.assertContains(response, 'id="ml-settings"')
        self.assertContains(response, "settingsSearch()")
