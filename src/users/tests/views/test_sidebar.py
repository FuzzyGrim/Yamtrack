from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from app.models import MediaTypes
from users.models import WeekStartDayChoices


class SidebarViewTests(TestCase):
    """Tests for the sidebar view."""

    def setUp(self):
        """Create user for the tests."""
        # Requests activate a language that would otherwise leak into later tests
        self.addCleanup(translation.deactivate)
        self.watch_regions_patcher = patch(
            "users.views.tmdb.watch_provider_regions",
            return_value=[("UNSET", "Disabled"), ("US", "United States")],
        )
        self.watch_regions_patcher.start()
        self.addCleanup(self.watch_regions_patcher.stop)

        self.credentials = {"username": "testuser", "password": "testpass123"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

    def test_preferences_get(self):
        """Test GET request to preferences view."""
        response = self.client.get(reverse("preferences"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "users/preferences.html")

        self.assertIn("media_types", response.context)
        self.assertIn(MediaTypes.TV.value, response.context["media_types"])
        self.assertIn(MediaTypes.MOVIE.value, response.context["media_types"])
        self.assertNotIn(MediaTypes.EPISODE.value, response.context["media_types"])

    def test_sidebar_post_update_preferences(self):
        """Test POST request to update preferences."""
        self.user.tv_enabled = True
        self.user.movie_enabled = True
        self.user.anime_enabled = True
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value, MediaTypes.ANIME.value],
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.tv_enabled)
        self.assertFalse(self.user.movie_enabled)
        self.assertTrue(self.user.anime_enabled)

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn("Settings updated", str(messages[0]))

    def test_sidebar_post_show_adult_titles(self):
        """Test POST request saves and clears the adult titles preference."""
        self.assertTrue(self.user.show_adult_titles)

        self.client.post(reverse("preferences"), {})
        self.user.refresh_from_db()
        self.assertFalse(self.user.show_adult_titles)

        self.client.post(reverse("preferences"), {"show_adult_titles": "on"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.show_adult_titles)

    def test_sidebar_post_show_tracker_mode(self):
        """Test POST request saves and clears show tracker mode."""
        self.assertFalse(self.user.show_tracker_mode)

        self.client.post(reverse("preferences"), {"show_tracker_mode": "on"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.show_tracker_mode)

        self.client.post(reverse("preferences"), {})
        self.user.refresh_from_db()
        self.assertFalse(self.user.show_tracker_mode)

    def test_enabling_show_tracker_mode_applies_presets_once(self):
        """Test turning the mode on applies its settings, which stay editable."""
        self.user.clickable_media_cards = False
        self.user.anime_enabled = True
        self.user.save()

        self.client.post(
            reverse("preferences"),
            {
                "show_tracker_mode": "on",
                "media_types_checkboxes": [MediaTypes.ANIME.value],
            },
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.clickable_media_cards)
        self.assertEqual(self.user.tv_sort, "latest_episode")
        self.assertTrue(self.user.tv_enabled)
        self.assertTrue(self.user.season_enabled)
        self.assertTrue(self.user.movie_enabled)
        self.assertFalse(self.user.anime_enabled)

        # Saving again with the mode already on keeps the user's own choices
        self.client.post(
            reverse("preferences"),
            {
                "show_tracker_mode": "on",
                "media_types_checkboxes": [MediaTypes.TV.value, MediaTypes.ANIME.value],
            },
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.clickable_media_cards)
        self.assertTrue(self.user.anime_enabled)
        self.assertFalse(self.user.movie_enabled)

    def test_show_tracker_mode_rendering(self):
        """Test the tab bar replaces the sidebar toggle only when enabled."""
        tab_bar_marker = '@click="isMobileMenuOpen = true"'
        sidebar_toggle_marker = '@click="isMobileMenuOpen = !isMobileMenuOpen"'

        response = self.client.get(reverse("preferences"))
        self.assertNotContains(response, tab_bar_marker)
        self.assertContains(response, sidebar_toggle_marker)

        self.user.show_tracker_mode = True
        self.user.save()

        response = self.client.get(reverse("preferences"))
        self.assertContains(response, tab_bar_marker)
        self.assertNotContains(response, sidebar_toggle_marker)
        self.assertContains(
            response,
            reverse(
                "medialist",
                kwargs={"username": self.user.username, "media_type": "tv"},
            ),
        )

    def test_sidebar_post_demo_user(self):
        """Test POST request from a demo user to preferences."""
        self.user.is_demo = True
        self.user.tv_enabled = True
        self.user.movie_enabled = False
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value, MediaTypes.MOVIE.value],
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.tv_enabled)
        self.assertFalse(self.user.movie_enabled)

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn("view-only for demo accounts", str(messages[0]))

    def test_obfuscate_unseen_episodes_post_enable(self):
        """Test enabling obfuscate_unseen_episodes via preferences."""
        self.user.obfuscate_unseen_episodes = False
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "obfuscate_unseen_episodes": "on",
                "media_types_checkboxes": [MediaTypes.TV.value],
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.obfuscate_unseen_episodes)

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn("Settings updated", str(messages[0]))

    def test_obfuscate_unseen_episodes_post_disable(self):
        """Test disabling obfuscate_unseen_episodes via preferences."""
        self.user.obfuscate_unseen_episodes = True
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value],
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertFalse(self.user.obfuscate_unseen_episodes)

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn("Settings updated", str(messages[0]))

    def test_clickable_media_cards_and_obfuscate_unseen_episodes(self):
        """Test updating both clickable_media_cards and obfuscate_unseen_episodes."""
        self.user.clickable_media_cards = False
        self.user.obfuscate_unseen_episodes = False
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "clickable_media_cards": "on",
                "obfuscate_unseen_episodes": "on",
                "media_types_checkboxes": [MediaTypes.TV.value],
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.clickable_media_cards)
        self.assertTrue(self.user.obfuscate_unseen_episodes)

    def test_obfuscate_unseen_episodes_post_demo_user(self):
        """Test that demo users cannot update obfuscate_unseen_episodes."""
        self.user.is_demo = True
        self.user.obfuscate_unseen_episodes = False
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "obfuscate_unseen_episodes": "on",
                "media_types_checkboxes": [MediaTypes.TV.value],
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertFalse(self.user.obfuscate_unseen_episodes)

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn("view-only for demo accounts", str(messages[0]))

    def test_post_updates_week_start_day_valid(self):
        """Posting a valid week_start_day updates the user preference."""
        self.assertEqual(self.user.week_start_day, WeekStartDayChoices.MONDAY)
        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value],
                "week_start_day": WeekStartDayChoices.SUNDAY,
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertEqual(self.user.week_start_day, WeekStartDayChoices.SUNDAY)

    def test_post_ignores_invalid_week_start_day(self):
        """Posting an invalid week_start_day leaves the value unchanged."""
        self.user.week_start_day = WeekStartDayChoices.SUNDAY
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value],
                "week_start_day": "saturday",
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertEqual(self.user.week_start_day, WeekStartDayChoices.SUNDAY)

    def test_post_updates_language_valid(self):
        """Posting a configured language saves it and confirms in that language."""
        self.assertEqual(self.user.language, "en")
        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value],
                "language": "it-it",
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertEqual(self.user.language, "it-it")

        with translation.override("it-it"):
            expected_message = translation.gettext("Settings updated.")
        self.assertNotEqual(expected_message, "Settings updated.")

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), expected_message)

    def test_post_ignores_invalid_language(self):
        """Posting a language not in LANGUAGES leaves the value unchanged."""
        self.user.language = "it-it"
        self.user.save()

        response = self.client.post(
            reverse("preferences"),
            {
                "media_types_checkboxes": [MediaTypes.TV.value],
                "language": "xx",
            },
        )
        self.assertRedirects(response, reverse("preferences"))

        self.user.refresh_from_db()
        self.assertEqual(self.user.language, "it-it")
