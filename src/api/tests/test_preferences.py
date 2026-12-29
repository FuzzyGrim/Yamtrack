from unittest.mock import patch

from users.models import MediaStatusChoices

from .base import YamtrackApiTestCase

REGIONS = [("", "Disabled"), ("IT", "Italy"), ("US", "United States")]


class PreferencesTests(YamtrackApiTestCase):
    """Tests for the general preferences endpoint."""

    def _patch(self, payload):
        return self.call_api(
            "patch",
            "api_me_preferences",
            payload=payload,
            headers=self.auth_headers,
        )

    def test_get_returns_only_the_general_preferences(self):
        """The general preferences should be returned without the web UI ones."""
        response = self.call_api("get", "api_me_preferences", headers=self.auth_headers)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["anime_enabled"])
        self.assertNotIn("episode_enabled", payload)
        self.assertTrue(payload["include_specials"])
        self.assertEqual(payload["language"], "en")
        self.assertTrue(payload["show_adult_titles"])
        self.assertEqual(payload["week_start_day"], "monday")
        self.assertEqual(payload["watch_provider_region"], "UNSET")
        self.assertNotIn("anime_layout", payload)
        self.assertNotIn("date_format", payload)

    def test_patch_updates_only_the_sent_fields(self):
        """Fields that aren't sent should keep their value."""
        response = self._patch(
            {"movie_enabled": False, "language": "it-it", "show_adult_titles": False},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["movie_enabled"])
        self.user1.refresh_from_db()
        self.assertFalse(self.user1.movie_enabled)
        self.assertTrue(self.user1.tv_enabled)
        self.assertEqual(self.user1.language, "it-it")
        self.assertFalse(self.user1.show_adult_titles)

    def test_patch_rejects_invalid_values(self):
        """Invalid values should return 400 instead of being ignored."""
        for field, value in (
            ("week_start_day", "friday"),
            ("language", "xx"),
            ("tv_enabled", "maybe"),
        ):
            with self.subTest(field=field):
                response = self._patch({field: value})

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])

    @patch("app.providers.tmdb.watch_provider_regions", return_value=REGIONS)
    def test_watch_provider_region_must_be_a_tmdb_region(self, _regions):
        """The region should be a TMDB region, empty to disable it, or UNSET."""
        for region in ("IT", "", "UNSET"):
            with self.subTest(region=region):
                response = self._patch({"watch_provider_region": region})

                self.assertEqual(response.status_code, 200)
                self.user1.refresh_from_db()
                self.assertEqual(self.user1.watch_provider_region, region)

        response = self._patch({"watch_provider_region": "ZZ"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("watch_provider_region", response.json()["errors"])

    @patch("app.providers.tmdb.watch_provider_regions", side_effect=Exception("down"))
    def test_watch_provider_region_is_disabled_without_tmdb(self, mock_regions):
        """Disabling the watch providers should work when TMDB is down."""
        self.user1.watch_provider_region = "IT"
        self.user1.save(update_fields=["watch_provider_region"])

        response = self._patch({"watch_provider_region": ""})

        self.assertEqual(response.status_code, 200)
        self.user1.refresh_from_db()
        self.assertEqual(self.user1.watch_provider_region, "")
        mock_regions.assert_not_called()

    def test_patch_without_known_fields_returns_bad_request(self):
        """Requests that change nothing should return 400 instead of 200."""
        for payload in ({}, {"tv_layout": "table"}, {"movie_enable": False}):
            with self.subTest(payload=payload):
                response = self._patch(payload)

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["detail"],
                    "No valid fields to update.",
                )

    def test_demo_user_cannot_update(self):
        """Demo accounts should get 403, as in the web UI."""
        self.user1.is_demo = True
        self.user1.save(update_fields=["is_demo"])

        response = self._patch({"tv_enabled": False})

        self.assertEqual(response.status_code, 403)
        self.user1.refresh_from_db()
        self.assertTrue(self.user1.tv_enabled)


class WebUIPreferencesTests(YamtrackApiTestCase):
    """Tests for the web UI preferences endpoint."""

    def _patch(self, payload):
        return self.call_api(
            "patch",
            "api_me_preferences_webui",
            payload=payload,
            headers=self.auth_headers,
        )

    def test_get_returns_only_the_web_ui_preferences(self):
        """The web UI preferences should be returned with the API values."""
        response = self.call_api(
            "get",
            "api_me_preferences_webui",
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["anime_layout"], "table")
        self.assertEqual(payload["date_format"], "Y-m-d")
        self.assertIsNone(payload["tv_status"])
        self.assertIsNone(payload["list_detail_status"])
        self.assertEqual(payload["lists_sort"], "update")
        self.assertNotIn("episode_layout", payload)
        self.assertNotIn("tv_enabled", payload)
        self.assertNotIn("watch_provider_region", payload)

    def test_patch_updates_only_the_sent_fields(self):
        """Fields that aren't sent should keep their value."""
        response = self._patch({"tv_layout": "table", "lists_sort": "name"})

        self.assertEqual(response.status_code, 200)
        self.user1.refresh_from_db()
        self.assertEqual(self.user1.tv_layout, "table")
        self.assertEqual(self.user1.movie_layout, "grid")
        self.assertEqual(self.user1.lists_sort, "name")

    def test_status_filters_use_the_api_status_values(self):
        """Status filters should take the API statuses, and null for all."""
        response = self._patch({"movie_status": 1, "list_detail_status": 3})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["movie_status"], 1)
        self.user1.refresh_from_db()
        self.assertEqual(self.user1.movie_status, MediaStatusChoices.IN_PROGRESS)
        self.assertEqual(self.user1.list_detail_status, MediaStatusChoices.COMPLETED)

        response = self._patch({"movie_status": None})

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["movie_status"])
        self.user1.refresh_from_db()
        self.assertEqual(self.user1.movie_status, MediaStatusChoices.ALL)

    def test_patch_rejects_invalid_values(self):
        """Invalid values should return 400 instead of being ignored."""
        for field, value in (
            ("tv_layout", "carousel"),
            ("movie_sort", "random"),
            ("movie_status", 9),
            ("lists_sort", "last_item_added"),
            ("date_format", "Y"),
        ):
            with self.subTest(field=field):
                response = self._patch({field: value})

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])

    def test_patch_without_known_fields_returns_bad_request(self):
        """Requests that change nothing should return 400 instead of 200."""
        for payload in ({}, {"tv_enabled": False}, {"tv_layuot": "table"}):
            with self.subTest(payload=payload):
                response = self._patch(payload)

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["detail"],
                    "No valid fields to update.",
                )

    def test_demo_user_cannot_update(self):
        """Demo accounts should get 403, as in the web UI."""
        self.user1.is_demo = True
        self.user1.save(update_fields=["is_demo"])

        response = self._patch({"tv_layout": "table"})

        self.assertEqual(response.status_code, 403)
        self.user1.refresh_from_db()
        self.assertEqual(self.user1.tv_layout, "grid")
