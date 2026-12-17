from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone

from app.models import Episode, MediaTypes, Season, Sources

from .base import YamtrackApiTestCase
from .helpers import (
    check_changes_history_entry_structure,
    check_consumption_structure,
    check_media_structure,
    check_minimized_lists_structure,
    check_pagination_structure,
)


class MediaEpisodeTests(YamtrackApiTestCase):
    """Validate episode endpoint contracts."""

    def test_episode_endpoints_reject_non_tv_media_type(self):
        """Episode endpoints should return 400 when media_type is not tv."""
        requests = [
            (
                "get",
                "api_media_episode_detail",
                ("movie", "tmdb", 1, 1, 1),
                None,
            ),
            (
                "patch",
                "api_media_episode_detail",
                ("movie", "tmdb", 1, 1, 1),
                {"notes": "x"},
            ),
            (
                "delete",
                "api_media_episode_detail",
                ("movie", "tmdb", 1, 1, 1),
                None,
            ),
            (
                "get",
                "api_media_episode_changes_history",
                ("movie", "tmdb", 1, 1, 1),
                None,
            ),
            (
                "get",
                "api_media_episode_consumption_history",
                ("movie", "tmdb", 1, 1, 1),
                None,
            ),
            (
                "get",
                "api_media_episode_consumption_entry_detail",
                ("movie", "tmdb", 1, 1, 1, 1),
                None,
            ),
            (
                "patch",
                "api_media_episode_consumption_entry_detail",
                ("movie", "tmdb", 1, 1, 1, 1),
                {"notes": "x"},
            ),
            (
                "delete",
                "api_media_episode_consumption_entry_detail",
                ("movie", "tmdb", 1, 1, 1, 1),
                None,
            ),
            (
                "get",
                "api_media_episode_lists",
                ("movie", "tmdb", 1, 1, 1),
                None,
            ),
            (
                "put",
                "api_media_episode_list_detail",
                ("movie", "tmdb", 1, 1, 1, 1),
                {},
            ),
            (
                "delete",
                "api_media_episode_list_detail",
                ("movie", "tmdb", 1, 1, 1, 1),
                None,
            ),
            (
                "post",
                "api_media_episode_sync",
                ("movie", "tmdb", 1, 1, 1),
                None,
            ),
        ]

        for method, url_name, args, payload in requests:
            with self.subTest(method=method, url_name=url_name):
                response = self.call_api(
                    method,
                    url_name,
                    args=args,
                    payload=payload,
                    headers=self.auth_headers,
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["detail"],
                    "Episodes are supported only for 'tv' media type.",
                )

    @patch("app.providers.services.get_media_metadata")
    def test_episode_detail_get_returns_expected_shape(self, mock_metadata):
        """Episode detail GET should return complete serialized payload."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        mock_metadata.return_value = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=season_item.season_number,
            episode_number=episode_item.episode_number,
            title=episode_item.title,
            image=episode_item.image,
        )

        response = self.call_api(
            "get",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["media_id"], tv_item.media_id)
        self.assertEqual(payload["source"], tv_item.source)
        self.assertEqual(payload["media_type"], MediaTypes.EPISODE.value)
        self.assertIn("consumptions", payload)
        self.assertIn("lists", payload)

    @patch("app.providers.services.get_media_metadata")
    def test_episode_detail_patch_with_invalid_field_returns_400(self, mock_metadata):
        """Episode PATCH with unknown field should return 400."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        mock_metadata.return_value = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=season_item.season_number,
            episode_number=episode_item.episode_number,
            title=episode_item.title,
            image=episode_item.image,
        )

        response = self.call_api(
            "patch",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            payload={"invalid_field": "value"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    @patch("app.providers.services.get_media_metadata")
    def test_episode_detail_delete_not_tracked_returns_404(self, mock_metadata):
        """Episode delete of untracked episode should return 404."""
        tv_item = self.items_by_type[MediaTypes.TV.value][1]

        mock_metadata.return_value = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=99,
            episode_number=99,
            title="Unknown Episode",
            image=None,
            synopsis="unknown",
            score=0,
            score_count=0,
        )

        response = self.call_api(
            "delete",
            "api_media_episode_detail",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id, 99, 99),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_episode_consumption_history_requires_authentication(self):
        """Episode consumption history should require authentication."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        response = self.client.get(
            reverse(
                "api_media_episode_consumption_history",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    episode_item.episode_number,
                ),
            )
        )

        self.assertEqual(response.status_code, 401)

    def test_episode_lists_requires_authentication(self):
        """Episode lists endpoint should require authentication."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        response = self.client.get(
            reverse(
                "api_media_episode_lists",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    episode_item.episode_number,
                ),
            )
        )

        self.assertEqual(response.status_code, 401)

    def test_episode_sync_requires_valid_season(self):
        """Episode sync should reject on non-existent parent season."""
        response = self.call_api(
            "post",
            "api_media_episode_sync",
            args=(MediaTypes.TV.value, "tmdb", "99999", 1, 1),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_episode_detail_get_invalid_media_id_returns_internal_server_error(
        self,
        _mock_metadata,
    ):
        """Episode detail GET should surface provider lookup failures."""
        response = self.call_api(
            "get",
            "api_media_episode_detail",
            args=(MediaTypes.TV.value, "tmdb", 999999, 1, 1),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_episode_detail_get_invalid_season_id_returns_internal_server_error(
        self,
        _mock_metadata,
    ):
        """Episode detail GET should surface provider errors on invalid season."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        response = self.call_api(
            "get",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                999,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    @patch("app.providers.services.get_media_metadata")
    def test_episode_detail_get_invalid_episode_id_returns_not_found(
        self, mock_metadata
    ):
        """Episode detail GET should return 404 for unknown episode number."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        mock_metadata.return_value = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=season_item.season_number,
            episode_number=1,
            title="Episode 1",
            image="https://example.com/ep-1.jpg",
        )

        response = self.call_api(
            "get",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                999,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_episode_detail_patch_updates_episode_fields(self):
        """Episode detail PATCH should update tracked episode fields."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        def _metadata_side_effect(media_type, *_args, **_kwargs):
            if media_type == "tv_with_seasons":
                return {
                    f"season/{season_item.season_number}": {"episodes": [{}, {}]},
                    "related": {
                        "seasons": [{"season_number": season_item.season_number}]
                    },
                }
            if media_type == "season":
                return self.build_episode_metadata(
                    tv_item=tv_item,
                    season_number=season_item.season_number,
                    episode_number=episode_item.episode_number,
                    title=episode_item.title,
                    image=episode_item.image,
                )
            return {}

        with patch(
            "app.models.providers.services.get_media_metadata",
            side_effect=_metadata_side_effect,
        ):
            response = self.call_api(
                "patch",
                "api_media_episode_detail",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    episode_item.episode_number,
                ),
                payload={"end_date": None, "notes": "updated episode notes"},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["media_type"], MediaTypes.EPISODE.value)
        self.assertIn("consumptions", payload)
        self.assertIn("details", payload)
        self.assertIsNone(payload["consumptions"][0]["end_date"])
        self.assertEqual(payload["consumptions"][0]["notes"], "updated episode notes")

    @patch("app.providers.services.get_media_metadata")
    def test_episode_detail_delete_tracked_episode_returns_204(self, mock_metadata):
        """Episode detail DELETE should remove tracked episode."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        mock_metadata.return_value = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=season_item.season_number,
            episode_number=episode_item.episode_number,
            title=episode_item.title,
            image=episode_item.image,
        )

        response = self.call_api(
            "delete",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 204)

    def test_episode_consumption_history_get_returns_paginated_payload(self):
        """Episode history endpoint should return paginated consumptions."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        episode = self.episode_medias[0]
        Episode.objects.filter(pk=episode.pk).update(
            end_date=timezone.now(),
            notes="episode watch notes",
        )

        response = self.call_api(
            "get",
            "api_media_episode_consumption_history",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        self.assertIn("results", payload)
        check_pagination_structure(
            self, payload["pagination"], total=1, limit=20, offset=0
        )
        for entry in payload["results"]:
            check_consumption_structure(self, entry)
        entry = payload["results"][0]
        self.assertEqual(entry["notes"], "episode watch notes")
        self.assertIsNone(entry["start_date"])
        self.assertEqual(entry["progressed_at"], entry["end_date"])
        self.assertIsNotNone(entry["end_date"])

    def test_episode_consumption_history_invalid_media_id_returns_not_found(self):
        """Episode history endpoint should return 404 for unknown media."""
        response = self.call_api(
            "get",
            "api_media_episode_consumption_history",
            args=(MediaTypes.TV.value, "tmdb", 999999, 1, 1),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Episode not found or not tracked.")

    def test_episode_consumption_history_invalid_season_id_returns_not_found(self):
        """Episode history endpoint should return 404 for unknown season."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        response = self.call_api(
            "get",
            "api_media_episode_consumption_history",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id, 999, 1),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Episode not found or not tracked.")

    def test_episode_consumption_history_invalid_episode_id_returns_not_found(self):
        """Episode history endpoint should return 404 for unknown episode."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        response = self.call_api(
            "get",
            "api_media_episode_consumption_history",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                999,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Episode not found or not tracked.")

    def test_episode_consumption_entry_detail_get_returns_expected_structure(self):
        """Episode history entry-detail GET should return serialized consumption."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        consumption_id = self.episode_medias[0].id

        response = self.call_api(
            "get",
            "api_media_episode_consumption_entry_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                consumption_id,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        check_consumption_structure(self, response.json())

    def test_episode_consumption_entry_detail_delete_removes_history_entry(self):
        """Episode history entry-detail DELETE should remove an existing row."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        consumption_id = self.episode_medias[0].id

        response = self.call_api(
            "delete",
            "api_media_episode_consumption_entry_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                consumption_id,
            ),
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 204)

    def test_episode_consumption_entry_detail_patch_updates_history_entry(self):
        """Episode history entry-detail PATCH should persist valid updates."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        consumption_id = self.episode_medias[0].id

        with patch(
            "app.models.providers.services.get_media_metadata",
            return_value={
                f"season/{season_item.season_number}": {"episodes": [{}, {}]},
                "related": {"seasons": [{"season_number": season_item.season_number}]},
            },
        ):
            response = self.call_api(
                "patch",
                "api_media_episode_consumption_entry_detail",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    episode_item.episode_number,
                    consumption_id,
                ),
                payload={"end_date": None, "notes": "updated history notes"},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_consumption_structure(self, payload)
        self.assertIsNone(payload["end_date"])
        self.assertEqual(payload["notes"], "updated history notes")

    def test_episode_consumption_entry_detail_patch_invalid_payload_returns_bad_request(
        self,
    ):
        """Episode history entry-detail PATCH should reject invalid values."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        consumption_id = self.episode_medias[0].id

        response = self.call_api(
            "patch",
            "api_media_episode_consumption_entry_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                consumption_id,
            ),
            payload={"end_date": "invalid-date"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_episode_lists_get_returns_lists(self):
        """Episode lists endpoint should return associated lists."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        list_id = self.lists_by_name["favorites"].id

        self.call_api(
            "put",
            "api_media_episode_list_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                list_id,
            ),
            payload={},
            headers=self.auth_headers,
        )

        response = self.call_api(
            "get",
            "api_media_episode_lists",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("results", payload)
        self.assertGreaterEqual(len(payload["results"]), 1)
        for entry in payload["results"]:
            check_minimized_lists_structure(self, entry)

    def test_episode_lists_get_invalid_ids_returns_empty_results(self):
        """Episode lists endpoint should return empty results for unknown ids."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]

        requests = [
            (MediaTypes.TV.value, "tmdb", 999999, 1, 1),
            (MediaTypes.TV.value, tv_item.source, tv_item.media_id, 999, 1),
            (
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                999,
            ),
        ]
        for args in requests:
            response = self.call_api(
                "get",
                "api_media_episode_lists",
                args=args,
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["results"], [])

    def test_episode_list_detail_put_adds_media_to_list(self):
        """Episode list-detail PUT should add episode to list."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        list_id = self.lists_by_name["favorites"].id

        response = self.call_api(
            "put",
            "api_media_episode_list_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                list_id,
            ),
            payload={},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(list_id, [entry["list_id"] for entry in response.json()])
        for entry in response.json():
            check_minimized_lists_structure(self, entry)

    def test_episode_lists_require_tv_media_type(self):
        """Episode list routes should reject media types other than TV."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        list_id = self.lists_by_name["favorites"].id
        args = (MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id, 1, 1)

        for method, url_name, extra_args in (
            ("get", "api_media_episode_lists", ()),
            ("put", "api_media_episode_list_detail", (list_id,)),
            ("delete", "api_media_episode_list_detail", (list_id,)),
        ):
            with self.subTest(method=method, url_name=url_name):
                response = self.call_api(
                    method,
                    url_name,
                    args=(*args, *extra_args),
                    headers=self.auth_headers,
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["detail"],
                    "Episodes are supported only for 'tv' media type.",
                )

    def test_episode_list_detail_delete_removes_media_from_list(self):
        """Episode list-detail DELETE should remove episode from list."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        list_id = self.lists_by_name["favorites"].id

        self.call_api(
            "put",
            "api_media_episode_list_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                list_id,
            ),
            payload={},
            headers=self.auth_headers,
        )

        response = self.call_api(
            "delete",
            "api_media_episode_list_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
                list_id,
            ),
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 204)

    def test_episode_changes_history_get_returns_paginated_payload(self):
        """Episode changes-history endpoint should return paginated entries."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        response = self.call_api(
            "get",
            "api_media_episode_changes_history",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        self.assertIn("results", payload)
        check_pagination_structure(self, payload["pagination"])
        for entry in payload["results"]:
            check_changes_history_entry_structure(self, entry)

    @patch("app.providers.tmdb.process_episodes", return_value=[])
    @patch("app.providers.services.get_media_metadata")
    def test_episode_sync_returns_ok(
        self,
        mock_metadata,
        _mock_process_episodes,
    ):
        """Episode sync endpoint should proxy to season sync and return OK."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]
        mock_metadata.return_value = {
            "title": "TV Show 1 - Season 1 Synced",
            "image": "https://example.com/season-1-synced.jpg",
            "episodes": [
                {
                    "episode_number": episode_item.episode_number,
                    "image": "https://example.com/episode-1-synced.jpg",
                }
            ],
        }

        response = self.call_api(
            "post",
            "api_media_episode_sync",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_episode_sync_invalid_ids_return_internal_server_error(
        self,
        _mock_metadata,
    ):
        """Episode sync should surface provider failures for invalid ids."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]

        requests = [
            (MediaTypes.TV.value, "tmdb", 999999, 1, 1),
            (MediaTypes.TV.value, tv_item.source, tv_item.media_id, 999, 1),
            (
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                999,
            ),
        ]
        for args in requests:
            response = self.call_api(
                "post",
                "api_media_episode_sync",
                args=args,
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 500)

    def test_episode_sync_rejects_manual_source(self):
        """Episode sync endpoint should reject manual source."""
        response = self.call_api(
            "post",
            "api_media_episode_sync",
            args=(MediaTypes.TV.value, Sources.MANUAL.value, 701, 1, 1),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_episode_detail_post_adds_new_watch_entry(self):
        """Episode POST should add a distinct watch entry each time (re-watch)."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        def _metadata_side_effect(media_type, *_args, **_kwargs):
            if media_type == "tv_with_seasons":
                return {
                    f"season/{season_item.season_number}": {"episodes": [{}, {}]},
                    "related": {
                        "seasons": [{"season_number": season_item.season_number}]
                    },
                }
            if media_type == "season":
                return self.build_episode_metadata(
                    tv_item=tv_item,
                    season_number=season_item.season_number,
                    episode_number=episode_item.episode_number,
                    title=episode_item.title,
                    image=episode_item.image,
                )
            return {}

        args = (
            MediaTypes.TV.value,
            tv_item.source,
            tv_item.media_id,
            season_item.season_number,
            episode_item.episode_number,
        )
        before = Episode.objects.filter(item=episode_item).count()

        with patch(
            "app.models.providers.services.get_media_metadata",
            side_effect=_metadata_side_effect,
        ):
            for _ in range(2):
                response = self.call_api(
                    "post",
                    "api_media_episode_consumption_history",
                    args=args,
                    payload={"notes": "rewatch"},
                    headers=self.auth_headers,
                )
                self.assertEqual(response.status_code, 201)

        self.assertEqual(Episode.objects.filter(item=episode_item).count(), before + 2)

    def test_episode_detail_post_untracked_season_returns_404(self):
        """Episode POST should fail, and track nothing, if the season is untracked."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        response = self.call_api(
            "post",
            "api_media_episode_consumption_history",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                episode_item.episode_number,
            ),
            headers=self.auth_headers2,
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            Episode.objects.filter(related_season__user=self.user2).exists(),
        )

    def test_episode_detail_post_untracked_manual_season_returns_404(self):
        """Episode POST should not create manual seasons."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        metadata = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=1,
            episode_number=1,
            title="Manual episode",
            image="https://example.com/episode.jpg",
        )

        with patch(
            "app.providers.services.get_media_metadata",
            return_value=metadata,
        ):
            response = self.call_api(
                "post",
                "api_media_episode_consumption_history",
                args=(MediaTypes.TV.value, Sources.MANUAL.value, "999999", 1, 1),
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            Episode.objects.filter(item__source=Sources.MANUAL.value).exists(),
        )

    def test_episode_detail_post_tracks_episode(self):
        """Episode detail POST should track an episode of a tracked season."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_number = 4

        with patch(
            "app.providers.services.get_media_metadata",
            side_effect=self._episode_metadata_side_effect(
                tv_item,
                season_item.season_number,
                episodes_count=5,
            ),
        ):
            response = self.call_api(
                "post",
                "api_media_episode_detail",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    episode_number,
                ),
                payload={},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        check_media_structure(self, payload)
        self.assertEqual(payload["item"]["media_type"], MediaTypes.EPISODE.value)
        self.assertEqual(payload["item"]["season_number"], season_item.season_number)
        self.assertEqual(payload["item"]["episode_number"], episode_number)
        self.assertTrue(payload["tracked"])
        self.assertIsNotNone(payload["end_date"])
        self.assertEqual(
            Episode.objects.filter(
                related_season=self.season_medias[0],
                item__episode_number=episode_number,
            ).count(),
            1,
        )

    def test_episode_detail_post_with_end_date(self):
        """Episode detail POST should store the given watch date."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]

        with patch(
            "app.providers.services.get_media_metadata",
            side_effect=self._episode_metadata_side_effect(
                tv_item,
                season_item.season_number,
                episodes_count=5,
            ),
        ):
            response = self.call_api(
                "post",
                "api_media_episode_detail",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    4,
                ),
                payload={"end_date": "2024-01-01T10:00:00Z"},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["end_date"].startswith("2024-01-01"))

    def test_episode_detail_post_rewatch_creates_new_entry(self):
        """Episode detail POST on a tracked episode should add a new watch."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]
        episode_item = self.items_by_type[MediaTypes.EPISODE.value][0]

        with patch(
            "app.providers.services.get_media_metadata",
            side_effect=self._episode_metadata_side_effect(
                tv_item,
                season_item.season_number,
                episodes_count=5,
            ),
        ):
            response = self.call_api(
                "post",
                "api_media_episode_detail",
                args=(
                    MediaTypes.TV.value,
                    tv_item.source,
                    tv_item.media_id,
                    season_item.season_number,
                    episode_item.episode_number,
                ),
                payload={},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            Episode.objects.filter(item=episode_item).count(),
            2,
        )

    def test_episode_detail_post_invalid_payload_returns_bad_request(self):
        """Episode detail POST with an invalid end_date should return 400."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]

        response = self.call_api(
            "post",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                4,
            ),
            payload={"end_date": "not-a-date"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_episode_detail_post_untracked_season_returns_bad_request(self):
        """Episode detail POST should fail if the user does not track the season."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        season_item = self.items_by_type[MediaTypes.SEASON.value][0]

        response = self.call_api(
            "post",
            "api_media_episode_detail",
            args=(
                MediaTypes.TV.value,
                tv_item.source,
                tv_item.media_id,
                season_item.season_number,
                4,
            ),
            payload={},
            headers=self.auth_headers2,
        )

        self.assertEqual(response.status_code, 400)

    def _episode_metadata_side_effect(self, tv_item, season_number, episodes_count):
        """Return a metadata stub for tracking episodes of a season."""

        def _metadata(media_type, *_args, **_kwargs):
            if media_type == "tv_with_seasons":
                return {
                    f"season/{season_number}": {
                        "episodes": [{} for _ in range(episodes_count)],
                    },
                    "related": {"seasons": [{"season_number": season_number}]},
                }
            if media_type == MediaTypes.EPISODE.value:
                return {
                    "title": tv_item.title,
                    "season_title": f"Season {season_number}",
                    "episode_title": "New episode",
                    "image": "https://example.com/new-episode.jpg",
                }
            return {}

        return _metadata

    def _post_episode_consumption(self, args=None, headers=None):
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        return self.call_api(
            "post",
            "api_media_episode_consumption_history",
            args=args or (MediaTypes.TV.value, tv_item.source, tv_item.media_id, 1, 2),
            payload={"end_date": "2025-01-02T20:00:00Z", "notes": "Rewatched"},
            headers=headers or self.auth_headers,
        )

    @patch("app.providers.services.get_media_metadata")
    def test_episode_consumption_history_post_adds_a_watch(self, mock_metadata):
        """Each POST should add a new watch of the episode."""
        mock_metadata.side_effect = self.tv_show_metadata
        watches = Episode.objects.filter(
            related_season=self.season_medias[0],
            item__episode_number=2,
        )
        watch_count = watches.count()

        for _ in range(2):
            response = self._post_episode_consumption()

            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()["notes"], "Rewatched")
            self.assertEqual(response.json()["end_date"], "2025-01-02T20:00:00Z")

        self.assertEqual(watches.count(), watch_count + 2)

    @patch("app.providers.services.get_media_metadata")
    def test_episode_consumption_history_post_unknown_episode_returns_not_found(
        self,
        mock_metadata,
    ):
        """An episode the season doesn't have should return 404."""
        mock_metadata.side_effect = self.tv_show_metadata
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        watch_count = Episode.objects.count()

        response = self._post_episode_consumption(
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id, 1, 9),
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Episode not found.")
        self.assertEqual(Episode.objects.count(), watch_count)

    @patch("app.providers.services.get_media_metadata")
    def test_episode_consumption_history_post_untracked_season_returns_not_found(
        self,
        mock_metadata,
    ):
        """An episode of a season the user doesn't track should return 404."""
        mock_metadata.side_effect = self.tv_show_metadata

        response = self._post_episode_consumption(headers=self.auth_headers2)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Season not found or not tracked.")
        self.assertFalse(Season.objects.filter(user=self.user2).exists())

    @patch("app.providers.services.get_media_metadata")
    def test_episode_consumption_history_post_untracked_manual_season_returns_404(
        self,
        mock_metadata,
    ):
        """An episode of an untracked manual season should not track the season."""
        mock_metadata.side_effect = self.tv_show_metadata

        response = self._post_episode_consumption(
            args=(MediaTypes.TV.value, Sources.MANUAL.value, "999999", 1, 1),
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            Season.objects.filter(item__source=Sources.MANUAL.value).exists(),
        )
