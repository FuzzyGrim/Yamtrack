from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID

from django.apps import apps
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from api.exceptions import ApiError, api_exception_handler
from api.helpers import MEDIA_STATUS_MAP
from app.models import (
    TV,
    Episode,
    Game,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from app.sync import SYNC_COOLDOWN

from .base import YamtrackApiTestCase
from .helpers import (
    WATCH_PROVIDERS_RESPONSE,
    check_changes_history_record_structure,
    check_complete_media_structure,
    check_consumption_structure,
    check_media_structure,
    check_minimized_lists_structure,
    check_pagination_structure,
    provider_api_error,
)


class MediaCoreTests(YamtrackApiTestCase):
    """Validate media endpoint behavior for core media types."""

    def setUp(self):
        """Set up."""
        super().setUp()

    def test_media_list_get_returns_paginated_payload(self):
        """Media list endpoint should return standard pagination payload."""
        response = self.call_api("get", "api_media_list", headers=self.auth_headers)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        check_pagination_structure(
            self,
            payload["pagination"],
            total=sum(
                len(items)
                for media_type, items in self.items_by_type.items()
                if media_type not in {MediaTypes.SEASON.value, MediaTypes.EPISODE.value}
            ),
            limit=20,
            offset=0,
        )
        self.assertIn("results", payload)
        for item in payload["results"]:
            check_media_structure(self, item)

    def test_media_list_get_with_type_filter_returns_filtered_results(self):
        """Media list endpoint should filter results by media type."""
        response = self.call_api(
            "get",
            "api_media_list",
            params={"media_type": MediaTypes.TV.value},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        self.assertIn("results", payload)
        check_pagination_structure(
            self,
            payload["pagination"],
            total=len(self.tv_medias),
            limit=20,
            offset=0,
        )
        for item in payload["results"]:
            check_media_structure(self, item)
            self.assertEqual(item["item"]["media_type"], MediaTypes.TV.value)

    def test_media_list_get_with_status_filter_returns_filtered_results(self):
        """Media list endpoint should filter results by status."""
        completed_movie = self.movie_medias[0]
        completed_movie.status = Status.COMPLETED.value
        completed_movie.save(update_fields=["status"])

        response = self.call_api(
            "get",
            "api_media_list",
            params={
                "media_type": MediaTypes.MOVIE.value,
                "status": "3",
            },
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("results", payload)
        self.assertGreaterEqual(len(payload["results"]), 1)
        for item in payload["results"]:
            check_media_structure(self, item)
            self.assertEqual(item["item"]["media_type"], MediaTypes.MOVIE.value)
            self.assertEqual(item["status"], 3)

    def test_media_list_get_accepts_every_documented_status(self):
        """Media list endpoint should accept every status value of the API."""
        for value in MEDIA_STATUS_MAP.values():
            with self.subTest(status=value):
                response = self.call_api(
                    "get",
                    "api_media_list",
                    params={"status": str(value)},
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 200)
                for item in response.json()["results"]:
                    self.assertEqual(item["status"], value)

    def test_media_list_get_with_search_filter_returns_filtered_results(self):
        """Media list endpoint should filter results by search query."""
        response = self.call_api(
            "get",
            "api_media_list",
            params={
                "media_type": MediaTypes.MOVIE.value,
                "search": "Movie 1",
            },
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("results", payload)
        self.assertGreaterEqual(len(payload["results"]), 1)
        for item in payload["results"]:
            check_media_structure(self, item)
            self.assertIn("movie 1", item["item"]["title"].lower())

    def test_media_list_get_with_sort_filter_returns_sorted_results(self):
        """Media list endpoint should sort results when requested."""
        response = self.call_api(
            "get",
            "api_media_list",
            params={"media_type": MediaTypes.MOVIE.value, "sort": "title_desc"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        titles = [item["item"]["title"] for item in payload["results"]]
        self.assertEqual(titles, sorted(titles, reverse=True))

    def test_media_list_get_with_exclude_filter_excludes_type(self):
        """Media list endpoint should exclude requested media types."""
        response = self.call_api(
            "get",
            "api_media_list",
            params={"exclude": MediaTypes.MOVIE.value},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        for item in payload["results"]:
            check_media_structure(self, item)
            self.assertNotEqual(item["item"]["media_type"], MediaTypes.MOVIE.value)

    def test_media_list_get_invalid_status_returns_bad_request(self):
        """Media list endpoint should reject unsupported status values."""
        response = self.call_api(
            "get",
            "api_media_list",
            params={"status": "abc"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_list_get_invalid_sort_returns_bad_request(self):
        """Media list endpoint should reject unsupported sort values."""
        response = self.call_api(
            "get",
            "api_media_list",
            params={"sort": "unknown_desc"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def _set_movie_fields(self, field, values):
        """Set a field on the tracked movies, in fixture order."""
        for media, value in zip(self.movie_medias, values, strict=True):
            setattr(media, field, value)
            media.save()

    def _get_movie_titles(self, sort):
        """Return the movie titles listed with the given sort."""
        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            params={"sort": sort},
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        return [item["item"]["title"] for item in response.json()["results"]]

    def test_media_type_list_sort_field_with_underscore(self):
        """Sorts whose field contains an underscore should be parsed correctly."""
        now = timezone.now()
        self._set_movie_fields(
            "start_date",
            [now - timedelta(days=1), now - timedelta(days=3), now - timedelta(days=2)],
        )

        self.assertEqual(
            self._get_movie_titles("start_date_asc"),
            ["Movie 2", "Movie 3", "Movie 1"],
        )
        self.assertEqual(
            self._get_movie_titles("start_date_desc"),
            ["Movie 1", "Movie 3", "Movie 2"],
        )

    def test_media_type_list_sort_respects_direction(self):
        """Sorts applied in descending order by the db should honor `_asc`."""
        self._set_movie_fields("score", [5, 9, 7])

        self.assertEqual(
            self._get_movie_titles("score_asc"),
            ["Movie 1", "Movie 3", "Movie 2"],
        )
        self.assertEqual(
            self._get_movie_titles("score_desc"),
            ["Movie 2", "Movie 3", "Movie 1"],
        )
        # Without a direction the sort is ascending
        self.assertEqual(
            self._get_movie_titles("score"),
            ["Movie 1", "Movie 3", "Movie 2"],
        )

    def test_media_type_list_sort_keeps_nulls_last(self):
        """Db sorts should keep null values last in both directions."""
        self._set_movie_fields("score", [5, None, 7])

        self.assertEqual(
            self._get_movie_titles("score_asc"),
            ["Movie 1", "Movie 3", "Movie 2"],
        )
        self.assertEqual(
            self._get_movie_titles("score_desc"),
            ["Movie 3", "Movie 1", "Movie 2"],
        )

    def test_media_list_all_types_sort_by_score_keeps_nulls_last(self):
        """Mixed media sorts should be supported and keep null values last."""
        self._set_movie_fields("score", [5, 9, 7])

        response = self.call_api(
            "get",
            "api_media_list",
            params={"sort": "score_desc", "limit": 200},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        scores = [item["score"] for item in response.json()["results"]]
        self.assertEqual(scores[:3], [9, 7, 5])
        self.assertTrue(all(score is None for score in scores[3:]))

    def test_media_type_list_episode_sorts(self):
        """Episode lists should support their own sorts and reject the others."""
        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.EPISODE.value,),
            params={"sort": "episode_number_desc"},
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 200)
        episode_numbers = [
            item["item"]["episode_number"] for item in response.json()["results"]
        ]
        self.assertEqual(episode_numbers, sorted(episode_numbers, reverse=True))
        for item in response.json()["results"]:
            self.assertEqual(item["status"], MEDIA_STATUS_MAP["Completed"])
            self.assertEqual(item["progress"], 1)

        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.EPISODE.value,),
            params={"sort": "score"},
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)

    def test_media_type_list_invalid_type_returns_bad_request(self):
        """Media-type list endpoint should reject unsupported media types."""
        response = self.call_api(
            "get",
            "api_media_type_list",
            args=("invalid",),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_type_list_get_returns_paginated_payload(self):
        """Media-type list endpoint should return standard pagination payload."""
        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        check_pagination_structure(
            self,
            payload["pagination"],
            total=len(self.movie_medias),
            limit=20,
            offset=0,
        )
        self.assertIn("results", payload)
        for item in payload["results"]:
            check_media_structure(self, item)

    def test_media_type_list_get_with_search_filter_returns_filtered_results(self):
        """Media-type list endpoint should filter by search query."""
        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            params={"search": "Movie 1"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("results", payload)
        self.assertGreaterEqual(len(payload["results"]), 1)
        for item in payload["results"]:
            check_media_structure(self, item)
            self.assertIn("movie 1", item["item"]["title"].lower())

    def test_media_type_list_get_with_sort_filter_returns_sorted_results(self):
        """Media-type list endpoint should sort by requested field."""
        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            params={"sort": "title_desc"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        titles = [item["item"]["title"] for item in payload["results"]]
        self.assertEqual(titles, sorted(titles, reverse=True))

    def test_media_type_list_get_with_status_filter_returns_filtered_results(self):
        """Media-type list endpoint should filter by status."""
        completed_movie = self.movie_medias[0]
        completed_movie.status = Status.COMPLETED.value
        completed_movie.save(update_fields=["status"])

        response = self.call_api(
            "get",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            params={"status": "3"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("results", payload)
        self.assertGreaterEqual(len(payload["results"]), 1)
        for item in payload["results"]:
            check_media_structure(self, item)
            self.assertEqual(item["status"], 3)

    def test_media_type_list_post_creates_media(self):
        """Media-type create endpoint should create new media items."""
        response = self.call_api(
            "post",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            payload={
                "source": "manual",
                "title": "Manual Movie",
                "image": "https://example.com/poster.jpg",
                "status": 3,
            },
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()

        check_media_structure(self, payload)
        manual_media_id = payload["item"]["media_id"]
        self.assertEqual(str(UUID(manual_media_id)), manual_media_id)
        self.assertEqual(payload["item"]["source"], "manual")
        self.assertEqual(payload["item"]["media_type"], MediaTypes.MOVIE.value)
        self.assertEqual(payload["status"], 3)
        self.assertEqual(
            Movie.objects.get(item__media_id=manual_media_id).status,
            Status.COMPLETED.value,
        )

    def test_media_type_list_post_game_progress_is_minutes(self):
        """Tracking a game should store the progress in minutes, like PATCH."""
        response = self._post_manual(
            MediaTypes.GAME.value,
            {"title": "Manual Game", "progress": 90},
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["progress"], 90)
        self.assertEqual(
            Game.objects.get(id=response.json()["consumption_id"]).progress,
            90,
        )

    def test_media_type_list_post_rejects_end_date_before_start_date(self):
        """Tracking a media should check the date order, like updating it."""
        response = self._post_manual(
            MediaTypes.MOVIE.value,
            {
                "title": "Manual Movie",
                "start_date": "2024-02-01T00:00:00Z",
                "end_date": "2024-01-01T00:00:00Z",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"],
            {"end_date": ["End date cannot be before start date."]},
        )
        self.assertFalse(Movie.objects.filter(item__title="Manual Movie").exists())

    def test_media_type_list_post_returns_form_errors_as_validation_errors(self):
        """Invalid media data should be returned in the validation error format."""
        response = self._post_manual(MediaTypes.MOVIE.value, {})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "detail": "Invalid request: title.",
                "errors": {"title": ["Title is required for this media type"]},
            },
        )

    def _post_manual(self, media_type, payload, headers=None):
        return self.call_api(
            "post",
            "api_media_type_list",
            args=(media_type,),
            payload={"source": "manual", **payload},
            headers=headers or self.auth_headers,
        )

    def test_media_type_list_post_manual_season_and_episode_with_parents(self):
        """Manual seasons and episodes should be linked to their parent media."""
        response = self._post_manual(MediaTypes.TV.value, {"title": "Manual Show"})
        self.assertEqual(response.status_code, 201)
        tv_id = response.json()["consumption_id"]

        response = self._post_manual(
            MediaTypes.SEASON.value,
            {"title": "S1", "season_number": 1, "parent_tv": tv_id},
        )
        self.assertEqual(response.status_code, 201)
        season_id = response.json()["consumption_id"]
        self.assertEqual(Season.objects.get(id=season_id).related_tv_id, tv_id)

        with patch(
            "app.providers.services.get_media_metadata",
            return_value={"season/1": {"episodes": []}},
        ):
            response = self._post_manual(
                MediaTypes.EPISODE.value,
                {"title": "E1", "episode_number": 1, "parent_season": season_id},
            )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            Episode.objects.filter(
                related_season_id=season_id,
                item__episode_number=1,
            ).exists(),
        )

    def test_media_type_list_post_manual_season_rejects_invalid_parent(self):
        """Manual seasons should reject a missing parent or one of another user."""
        response = self._post_manual(
            MediaTypes.TV.value,
            {"title": "Other Show"},
            headers=self.auth_headers2,
        )
        self.assertEqual(response.status_code, 201)
        other_tv_id = response.json()["consumption_id"]

        invalid_payloads = [
            {"title": "S1", "season_number": 1},
            {"title": "S1", "season_number": 1, "parent_tv": other_tv_id},
            {"title": "S1", "season_number": 1, "parent_tv": self.tv_medias[0].id},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self._post_manual(MediaTypes.SEASON.value, payload)
                self.assertEqual(response.status_code, 400)

    def test_media_type_list_post_provider_rejects_invalid_source(self):
        """Tracking from a provider should reject sources invalid for the type."""
        response = self.call_api(
            "post",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            payload={"source": Sources.MAL.value, "media_id": "501"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def _post_provider(self, media_type, payload):
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        return self.call_api(
            "post",
            "api_media_type_list",
            args=(media_type,),
            payload={
                "source": tv_item.source,
                "media_id": tv_item.media_id,
                **payload,
            },
            headers=self.auth_headers,
        )

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_tracks_a_provider_season(self, mock_metadata):
        """A season from a provider should be tracked with the request data."""
        mock_metadata.side_effect = self.tv_show_metadata

        response = self._post_provider(
            MediaTypes.SEASON.value,
            {"season_number": 4, "status": 0, "score": 8, "notes": "Next"},
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["item"]["season_number"], 4)
        self.assertEqual(response.json()["status"], 0)
        season = Season.objects.get(
            item__media_id=self.tv_medias[0].item.media_id,
            item__season_number=4,
            user=self.user1,
        )
        self.assertEqual(season.status, Status.PLANNING.value)
        self.assertEqual(season.score, 8)
        self.assertEqual(season.notes, "Next")
        self.assertEqual(season.related_tv, self.tv_medias[0])

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_provider_season_already_tracked_returns_conflict(
        self,
        mock_metadata,
    ):
        """Tracking again a tracked season should return 409."""
        mock_metadata.side_effect = self.tv_show_metadata

        response = self._post_provider(MediaTypes.SEASON.value, {"season_number": 1})

        self.assertEqual(response.status_code, 409)

    def test_media_type_list_post_provider_season_and_episode_require_numbers(self):
        """Seasons and episodes from a provider should require their numbers."""
        cases = (
            (MediaTypes.SEASON.value, {}, ["season_number"]),
            (MediaTypes.EPISODE.value, {}, ["season_number", "episode_number"]),
            (MediaTypes.EPISODE.value, {"season_number": 1}, ["episode_number"]),
        )
        for media_type, payload, fields in cases:
            with self.subTest(media_type=media_type, payload=payload):
                response = self._post_provider(media_type, payload)

                self.assertEqual(response.status_code, 400)
                msg = f"This field is required to track a {media_type} from a provider."
                self.assertEqual(
                    response.json()["errors"],
                    {field: [msg] for field in fields},
                )

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_watches_a_provider_episode(self, mock_metadata):
        """An episode from a provider should get a new watch."""
        mock_metadata.side_effect = self.tv_show_metadata
        season = self.season_medias[0]
        watches = Episode.objects.filter(
            related_season=season,
            item__episode_number=2,
        )
        watch_count = watches.count()

        response = self._post_provider(
            MediaTypes.EPISODE.value,
            {
                "season_number": 1,
                "episode_number": 2,
                "end_date": "2025-01-02T20:00:00Z",
                "notes": "Rewatched",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["item"]["episode_number"], 2)
        self.assertEqual(watches.count(), watch_count + 1)
        watch = watches.order_by("-id").first()
        self.assertEqual(watch.end_date, datetime(2025, 1, 2, 20, tzinfo=UTC))
        self.assertEqual(watch.notes, "Rewatched")

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_provider_episode_tracks_its_season(
        self,
        mock_metadata,
    ):
        """Watching an episode of an untracked season should track the season."""
        mock_metadata.side_effect = self.tv_show_metadata

        response = self._post_provider(
            MediaTypes.EPISODE.value,
            {"season_number": 4, "episode_number": 1},
        )

        self.assertEqual(response.status_code, 201)
        season = Season.objects.get(
            item__media_id=self.tv_medias[0].item.media_id,
            item__season_number=4,
            user=self.user1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)
        self.assertTrue(
            Episode.objects.filter(
                related_season=season,
                item__episode_number=1,
            ).exists(),
        )

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_provider_episode_not_in_season_returns_not_found(
        self,
        mock_metadata,
    ):
        """Watching an episode the provider doesn't have should return 404."""
        mock_metadata.side_effect = self.tv_show_metadata
        episode_count = Episode.objects.count()

        response = self._post_provider(
            MediaTypes.EPISODE.value,
            {"season_number": 1, "episode_number": 9},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Episode not found.")
        self.assertEqual(Episode.objects.count(), episode_count)

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_provider_ignores_season_number_of_movies(
        self,
        mock_metadata,
    ):
        """Only seasons and episodes should have a season number."""
        mock_metadata.return_value = {
            "title": "New Movie",
            "image": "https://example.com/new-movie.jpg",
            "max_progress": 1,
            "related": {},
        }

        response = self.call_api(
            "post",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            payload={"source": "tmdb", "media_id": "9999", "season_number": 3},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 201)
        item = Item.objects.get(media_id="9999", media_type=MediaTypes.MOVIE.value)
        self.assertIsNone(item.season_number)

    @patch("app.providers.services.get_media_metadata")
    def test_media_type_list_post_provider_already_tracked_returns_conflict(
        self,
        mock_metadata,
    ):
        """Tracking again a media allowed only once per user should return 409."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        mock_metadata.return_value = {
            "title": tv_item.title,
            "image": tv_item.image,
            "max_progress": None,
            "related": {"seasons": []},
        }
        response = self.call_api(
            "post",
            "api_media_type_list",
            args=(MediaTypes.TV.value,),
            payload={"source": tv_item.source, "media_id": tv_item.media_id},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            TV.objects.filter(item=tv_item, user=self.user1).count(),
            1,
        )

    def test_media_type_list_post_invalid_type_returns_bad_request(self):
        """Media-type create endpoint should reject unsupported media types."""
        response = self.call_api(
            "post",
            "api_media_type_list",
            args=("invalid",),
            payload={"source": "tmdb", "media_id": "501"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_type_list_post_missing_body_returns_bad_request(self):
        """Media-type create endpoint should reject missing payloads."""
        response = self.call_api(
            "post",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_type_list_post_missing_media_id_returns_bad_request(self):
        """Provider-backed create should require media_id."""
        response = self.call_api(
            "post",
            "api_media_type_list",
            args=(MediaTypes.MOVIE.value,),
            payload={"source": "tmdb"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_get_returns_expected_shape(self, mock_metadata):
        """Media detail GET should return a complete serialized payload."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        mock_metadata.return_value = {
            "media_id": 1,
            "source": "tmdb",
            "source_url": "https://www.themoviedb.org/tv/1",
            "media_type": "tv",
            "title": "Pride",
            "max_progress": 11,
            "image": "https://image.tmdb.org/t/p/w500/rnahKduAA2VZFgrXemu97Fh6OD2.jpg",
            "synopsis": "Haru Satonaka is the captain of an ice-hockey team, a star...",
            "genres": ["Drama"],
            "score": 7.8,
            "score_count": 30,
            "details": {
                "format": "TV",
                "first_air_date": "2004-01-12",
                "last_air_date": "2004-03-22",
                "status": "Ended",
                "seasons": 1,
                "episodes": 11,
                "runtime": "1h 0m",
                "studios": ["Fuji Television Network"],
                "country": "Japan",
                "languages": ["Japanese"],
            },
            "related": {
                "seasons": [
                    {
                        "source": "tmdb",
                        "media_type": "season",
                        "image": "https://image.tmdb.org/t/p/w500/nCcGD18HmDFunCl8KBigqUPlIi8.jpg",
                        "media_id": 1,
                        "title": "Pride",
                        "season_number": 1,
                        "season_title": "Season 1",
                        "first_air_date": "2004-01-12",
                        "max_progress": 11,
                    }
                ],
                "recommendations": [
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/7t6iXlbfoBSfVyINLRHms5kqfze.jpg",
                        "media_id": 281401,
                        "title": "Finding Her Edge",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/poQgqeiKzA50etdQoJxELMA6M4s.jpg",
                        "media_id": 68780,
                        "title": "Star",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/qmQqRCHIdlQvnbFG3xh4OnkznVJ.jpg",
                        "media_id": 78749,
                        "title": "Transit Girls",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/g1sYAQt0OeCxzyfagSEqxUlsLnt.jpg",
                        "media_id": 271607,
                        "title": "The Fragrant Flower Blooms with Dignity",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/S0xduJgRyZCDVzTjtZVuHIGlhj.jpg",
                        "media_id": 156510,
                        "title": "Bibliophile Princess",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/i6gZ7fVpLBK3l5FkxCzMtEtT7Bz.jpg",
                        "media_id": 2822,
                        "title": "Felicity",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/tOKUKERvfaOf7Dy2IAKT5HYYXJJ.jpg",
                        "media_id": 133908,
                        "title": "SkyMed",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/7Zm7epVFEovMEVLpM6FvrjhaNXn.jpg",
                        "media_id": 881,
                        "title": "Days of Our Lives",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/lU2oU80UhGREf1dJBRb756KWEWJ.jpg",
                        "media_id": 37565,
                        "title": "Tsubasa RESERVoir CHRoNiCLE",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/mN3kMuh7Cy9byeySK6pymnpIOZO.jpg",
                        "media_id": 1054,
                        "title": "The Young and the Restless",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/ys1VsQYMNMlQIKt3eCx2DWUZcxW.jpg",
                        "media_id": 36837,
                        "title": "His and Her Circumstances",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/vxtmMvfTOYRL4fQn9B8Pla6oH2N.jpg",
                        "media_id": 22104,
                        "title": "Touch",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/mxkKDJNZg9z9WHC98qTGALPHlKL.jpg",
                        "media_id": 42893,
                        "title": "Hotaru no Hikari: It's Only a Little Light in My...",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/qetD01amQRFX5ibXQ7rWLe6togE.jpg",
                        "media_id": 287591,
                        "title": "In the Clear Moonlit Dusk",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/zvUrE0KPWxKDPLtJWAfDIcdP7zl.jpg",
                        "media_id": 68786,
                        "title": "Hirugao: Love Affairs in the Afternoon",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/5k7bkqolsaJVCj321gLkuikk2Ax.jpg",
                        "media_id": 232926,
                        "title": "7th Time Loop: The Villainess Enjoys a Carefree...",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/nASkt8izgpR4toMYgiAnxfjWcE2.jpg",
                        "media_id": 94245,
                        "title": "Swagger",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/iKMCbTAkEgvA97M8Isdqp4t12Cf.jpg",
                        "media_id": 92875,
                        "title": "Sanditon",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/vycEpFfopE9M6AjCEubMOnrYSKm.jpg",
                        "media_id": 5325,
                        "title": "Army Wives",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/ejqfETzpBBnR89btARDKrLsv8dp.jpg",
                        "media_id": 72026,
                        "title": "Love and Lies",
                    },
                ],
            },
            "tvdb_id": 84831,
            "external_links": {
                "IMDb": "https://www.imdb.com/title/tt0416409/",
                "TVDB": "https://www.thetvdb.com/dereferrer/series/84831",
                "Wikidata": "https://www.wikidata.org/wiki/Q2040235",
            },
            "last_episode_season": 1,
            "next_episode_season": None,
            "providers": {
                "JP": {
                    "link": "https://www.themoviedb.org/tv/1/watch?locale=JP",
                    "flatrate": [
                        {
                            "logo_path": "/pbpMk2JmcoNnQwx5JGpXngfoWtp.jpg",
                            "provider_id": 8,
                            "provider_name": "Netflix",
                            "display_priority": 0,
                        },
                        {
                            "logo_path": "/dpR8r13zWDeUR0QkzWidrdMxa56.jpg",
                            "provider_id": 1796,
                            "provider_name": "Netflix Standard with Ads",
                            "display_priority": 24,
                        },
                        {
                            "logo_path": "/8QWktqRs0xcar91ncdWx1EJkTuY.jpg",
                            "provider_id": 2498,
                            "provider_name": "FOD Channel Amazon Channel",
                            "display_priority": 48,
                        },
                        {
                            "logo_path": "/9EWAEok40O0HVhV0MYJmlE4LhGy.jpg",
                            "provider_id": 2683,
                            "provider_name": "FOD",
                            "display_priority": 80,
                        },
                    ],
                }
            },
        }

        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_complete_media_structure(self, payload)

    def test_media_detail_get_invalid_type_returns_bad_request(self):
        """Media detail endpoint should reject unsupported media types."""
        response = self.call_api(
            "get",
            "api_media_detail",
            args=("invalid", "tmdb", 501),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_detail_get_invalid_media_id_returns_internal_server_error(self):
        """Media detail endpoint currently returns 500 for invalid provider ids."""
        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_patch_updates_media_fields(self, mock_metadata):
        """Media detail PATCH should update mutable media fields."""
        status = 2
        score = 8
        notes = "Great TV show!"
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        mock_metadata.return_value = {
            "media_id": 1,
            "source": "tmdb",
            "source_url": "https://www.themoviedb.org/tv/1",
            "media_type": "tv",
            "title": "Pride",
            "max_progress": 11,
            "image": "https://image.tmdb.org/t/p/w500/rnahKduAA2VZFgrXemu97Fh6OD2.jpg",
            "synopsis": "Haru Satonaka is the captain of an ice-hockey team, a star...",
            "genres": ["Drama"],
            "score": 7.8,
            "score_count": 30,
            "details": {
                "format": "TV",
                "first_air_date": "2004-01-12",
                "last_air_date": "2004-03-22",
                "status": "Ended",
                "seasons": 1,
                "episodes": 11,
                "runtime": "1h 0m",
                "studios": ["Fuji Television Network"],
                "country": "Japan",
                "languages": ["Japanese"],
            },
            "related": {
                "seasons": [
                    {
                        "source": "tmdb",
                        "media_type": "season",
                        "image": "https://image.tmdb.org/t/p/w500/nCcGD18HmDFunCl8KBigqUPlIi8.jpg",
                        "media_id": 1,
                        "title": "Pride",
                        "season_number": 1,
                        "season_title": "Season 1",
                        "first_air_date": "2004-01-12",
                        "max_progress": 11,
                    }
                ],
                "recommendations": [
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/7t6iXlbfoBSfVyINLRHms5kqfze.jpg",
                        "media_id": 281401,
                        "title": "Finding Her Edge",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/poQgqeiKzA50etdQoJxELMA6M4s.jpg",
                        "media_id": 68780,
                        "title": "Star",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/qmQqRCHIdlQvnbFG3xh4OnkznVJ.jpg",
                        "media_id": 78749,
                        "title": "Transit Girls",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/g1sYAQt0OeCxzyfagSEqxUlsLnt.jpg",
                        "media_id": 271607,
                        "title": "The Fragrant Flower Blooms with Dignity",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/S0xduJgRyZCDVzTjtZVuHIGlhj.jpg",
                        "media_id": 156510,
                        "title": "Bibliophile Princess",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/i6gZ7fVpLBK3l5FkxCzMtEtT7Bz.jpg",
                        "media_id": 2822,
                        "title": "Felicity",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/tOKUKERvfaOf7Dy2IAKT5HYYXJJ.jpg",
                        "media_id": 133908,
                        "title": "SkyMed",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/7Zm7epVFEovMEVLpM6FvrjhaNXn.jpg",
                        "media_id": 881,
                        "title": "Days of Our Lives",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/lU2oU80UhGREf1dJBRb756KWEWJ.jpg",
                        "media_id": 37565,
                        "title": "Tsubasa RESERVoir CHRoNiCLE",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/mN3kMuh7Cy9byeySK6pymnpIOZO.jpg",
                        "media_id": 1054,
                        "title": "The Young and the Restless",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/ys1VsQYMNMlQIKt3eCx2DWUZcxW.jpg",
                        "media_id": 36837,
                        "title": "His and Her Circumstances",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/vxtmMvfTOYRL4fQn9B8Pla6oH2N.jpg",
                        "media_id": 22104,
                        "title": "Touch",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/mxkKDJNZg9z9WHC98qTGALPHlKL.jpg",
                        "media_id": 42893,
                        "title": "Hotaru no Hikari: It's Only a Little Light in My...",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/qetD01amQRFX5ibXQ7rWLe6togE.jpg",
                        "media_id": 287591,
                        "title": "In the Clear Moonlit Dusk",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/zvUrE0KPWxKDPLtJWAfDIcdP7zl.jpg",
                        "media_id": 68786,
                        "title": "Hirugao: Love Affairs in the Afternoon",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/5k7bkqolsaJVCj321gLkuikk2Ax.jpg",
                        "media_id": 232926,
                        "title": "7th Time Loop: The Villainess Enjoys a Carefree...",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/nASkt8izgpR4toMYgiAnxfjWcE2.jpg",
                        "media_id": 94245,
                        "title": "Swagger",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/iKMCbTAkEgvA97M8Isdqp4t12Cf.jpg",
                        "media_id": 92875,
                        "title": "Sanditon",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/vycEpFfopE9M6AjCEubMOnrYSKm.jpg",
                        "media_id": 5325,
                        "title": "Army Wives",
                    },
                    {
                        "source": "tmdb",
                        "media_type": "tv",
                        "image": "https://image.tmdb.org/t/p/w500/ejqfETzpBBnR89btARDKrLsv8dp.jpg",
                        "media_id": 72026,
                        "title": "Love and Lies",
                    },
                ],
            },
            "tvdb_id": 84831,
            "external_links": {
                "IMDb": "https://www.imdb.com/title/tt0416409/",
                "TVDB": "https://www.thetvdb.com/dereferrer/series/84831",
                "Wikidata": "https://www.wikidata.org/wiki/Q2040235",
            },
            "last_episode_season": 1,
            "next_episode_season": None,
            "providers": {
                "JP": {
                    "link": "https://www.themoviedb.org/tv/1/watch?locale=JP",
                    "flatrate": [
                        {
                            "logo_path": "/pbpMk2JmcoNnQwx5JGpXngfoWtp.jpg",
                            "provider_id": 8,
                            "provider_name": "Netflix",
                            "display_priority": 0,
                        },
                        {
                            "logo_path": "/dpR8r13zWDeUR0QkzWidrdMxa56.jpg",
                            "provider_id": 1796,
                            "provider_name": "Netflix Standard with Ads",
                            "display_priority": 24,
                        },
                        {
                            "logo_path": "/8QWktqRs0xcar91ncdWx1EJkTuY.jpg",
                            "provider_id": 2498,
                            "provider_name": "FOD Channel Amazon Channel",
                            "display_priority": 48,
                        },
                        {
                            "logo_path": "/9EWAEok40O0HVhV0MYJmlE4LhGy.jpg",
                            "provider_id": 2683,
                            "provider_name": "FOD",
                            "display_priority": 80,
                        },
                    ],
                }
            },
        }

        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id),
            payload={"status": status, "score": score, "notes": notes},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_complete_media_structure(self, payload)
        self.assertEqual(payload["consumptions"][0]["status"], status)
        self.assertEqual(payload["consumptions"][0]["score"], score)
        self.assertEqual(payload["consumptions"][0]["notes"], notes)

    def test_media_detail_patch_invalid_type_returns_bad_request(self):
        """Media detail PATCH should reject unsupported media types."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "patch",
            "api_media_detail",
            args=("invalid", movie_item.source, movie_item.media_id),
            payload={"status": 3},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_detail_patch_invalid_media_id_returns_not_found(self):
        """Media detail PATCH should return not found for unknown provider ids."""
        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            payload={"status": 3},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_media_detail_patch_with_unknown_field_returns_bad_request(self):
        """Media PATCH should reject fields outside the allowed whitelist."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            payload={"unknown_field": "value"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("no valid fields", response.json().get("detail", "").lower())

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_get_normalizes_provider_details(self, mock_metadata):
        """Provider details should be normalized whatever their format."""
        cases = (
            (
                MediaTypes.BOARDGAME.value,
                Sources.BGG.value,
                {
                    "year": "2017",
                    "players": "2-4 players",
                    "playtime": "60 min",
                    "min_age": "12+",
                    "designers": "Ann, Bob",
                    "publishers": None,
                },
                {
                    "year": 2017,
                    "players": ["2", "4"],
                    "playtime": 60,
                    "min_age": 12,
                    "designers": ["Ann", "Bob"],
                    "publishers": None,
                },
            ),
            (
                MediaTypes.BOARDGAME.value,
                Sources.BGG.value,
                {"year": None, "players": None, "playtime": "a while"},
                {"year": None, "players": None, "playtime": "a while"},
            ),
            (
                MediaTypes.BOOK.value,
                Sources.OPENLIBRARY.value,
                {"publishers": ["Penguin", "Vintage"]},
                {"publishers": ["Penguin", "Vintage"]},
            ),
        )
        for media_type, source, details, expected in cases:
            with self.subTest(media_type=media_type, details=details):
                mock_metadata.return_value = {
                    "media_id": "1",
                    "source": source,
                    "media_type": media_type,
                    "title": "Title",
                    "max_progress": None,
                    "details": details,
                    "related": {},
                }
                response = self.call_api(
                    "get",
                    "api_media_detail",
                    args=(media_type, source, "1"),
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["details"], expected)

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_patch_null_clears_nullable_field(self, mock_metadata):
        """Media PATCH with a null value should clear a nullable field."""
        movie = self.movie_medias[0]
        mock_metadata.return_value = {
            "media_id": movie.item.media_id,
            "source": movie.item.source,
            "media_type": MediaTypes.MOVIE.value,
            "title": movie.item.title,
            "max_progress": 1,
            "related": {},
        }
        movie.score = 7
        movie.save()

        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id),
            payload={"score": None},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        movie.refresh_from_db()
        self.assertIsNone(movie.score)

    def test_media_detail_patch_rejects_end_date_before_stored_start_date(self):
        """Media PATCH should validate end_date against the stored start_date."""
        movie = self.movie_medias[0]
        movie.start_date = datetime(2024, 6, 1, tzinfo=UTC)
        movie.save(update_fields=["start_date"])

        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id),
            payload={"end_date": "2024-01-01"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json()["errors"])
        movie.refresh_from_db()
        self.assertIsNone(movie.end_date)

    def test_media_detail_patch_null_on_non_nullable_field_returns_bad_request(self):
        """Media PATCH should reject a null value for a non-nullable field."""
        movie = self.movie_medias[0]
        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id),
            payload={"status": None},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("status", response.json()["errors"])

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_media_detail_patch_provider_error_does_not_save(self, _mock_metadata):
        """Media PATCH shouldn't save changes when the provider request fails."""
        movie = self.movie_medias[0]
        response = self.call_api(
            "patch",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id),
            payload={"score": 4},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)
        movie.refresh_from_db()
        self.assertNotEqual(movie.score, 4)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_server_error_hides_exception_without_debug(self, _mock_metadata):
        """Server errors shouldn't expose the exception message without DEBUG."""
        movie = self.movie_medias[0]
        args = (MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id)

        with self.settings(DEBUG=False), self.assertLogs("api.exceptions", "ERROR"):
            response = self.call_api(
                "get", "api_media_detail", args=args, headers=self.auth_headers
            )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("boom", response.content.decode())

    def test_errors_add_exception_only_with_debug(self):
        """The exception message should be returned only when DEBUG is enabled."""
        # The handler is tested directly, since enabling DEBUG during a request
        # activates the debug toolbar, whose urls are registered only at startup
        exc = Exception("boom")
        api_error = ApiError("Not found.", 404, exc=exc)

        with self.settings(DEBUG=False):
            response = api_exception_handler(api_error, {})
            self.assertEqual(response.data, {"detail": "Not found."})
            with self.assertLogs("api.exceptions", level="ERROR"):
                response = api_exception_handler(exc, {})
            self.assertEqual(response.status_code, 500)
            self.assertEqual(response.data, {"detail": "Internal server error."})

        with self.settings(DEBUG=True):
            response = api_exception_handler(api_error, {})
            self.assertEqual(response.data, {"detail": "Not found.", "debug": "boom"})
            with self.assertLogs("api.exceptions", level="ERROR"):
                response = api_exception_handler(exc, {})
            self.assertEqual(
                response.data,
                {"detail": "Internal server error.", "debug": "boom"},
            )

    def test_provider_errors_return_the_provider_message(self):
        """Provider failures should return a 404 or a 502 with their message."""
        movie = self.movie_medias[0]
        args = (MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id)

        for provider_status, status in (
            (404, 404),
            (401, 502),
            (503, 502),
            (None, 502),
        ):
            with self.subTest(provider_status=provider_status):
                with self.assertLogs("app.providers.services", "ERROR"):
                    error = provider_api_error(provider_status)
                with patch(
                    "app.providers.services.get_media_metadata",
                    side_effect=error,
                ):
                    response = self.call_api(
                        "get", "api_media_detail", args=args, headers=self.auth_headers
                    )
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {"detail": str(error)})

    def test_provider_error_during_patch_does_not_save(self):
        """Media PATCH shouldn't save changes when the provider fails."""
        movie = self.movie_medias[0]
        with self.assertLogs("app.providers.services", "ERROR"):
            error = provider_api_error(503)

        with patch("app.providers.services.get_media_metadata", side_effect=error):
            response = self.call_api(
                "patch",
                "api_media_detail",
                args=(MediaTypes.MOVIE.value, movie.item.source, movie.item.media_id),
                payload={"score": 4},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 502)
        movie.refresh_from_db()
        self.assertNotEqual(movie.score, 4)

    def test_media_changes_history_returns_paginated_payload(self):
        """Changes history endpoint should return change entries."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "get",
            "api_media_changes_history",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        check_pagination_structure(
            self,
            payload["pagination"],
            total=3,
            limit=20,
            offset=0,
        )
        self.assertIn("results", payload)
        for item in payload["results"]:
            check_changes_history_record_structure(self, item)

    def test_media_changes_history_invalid_type_returns_bad_request(self):
        """Changes history endpoint should reject unsupported media types."""
        response = self.call_api(
            "get",
            "api_media_changes_history",
            args=("invalid", "tmdb", 501),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_changes_history_invalid_media_id_returns_not_found(self):
        """Changes history endpoint should return not found for unknown provider ids."""
        response = self.call_api(
            "get",
            "api_media_changes_history",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_media_consumption_history_returns_paginated_payload(self):
        """Consumption history endpoint should return consumption entries."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "get",
            "api_media_consumption_history",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        check_pagination_structure(
            self,
            payload["pagination"],
            total=1,
            limit=20,
            offset=0,
        )
        self.assertIn("results", payload)
        for item in payload["results"]:
            check_consumption_structure(self, item)

    def test_media_consumption_history_invalid_type_returns_bad_request(self):
        """Consumption history endpoint should reject unsupported media types."""
        response = self.call_api(
            "get",
            "api_media_consumption_history",
            args=("invalid", "tmdb", 501),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_consumption_history_invalid_media_id_returns_not_found(self):
        """Consumption history endpoint should return not found for unknown ids."""
        response = self.call_api(
            "get",
            "api_media_consumption_history",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def _movie_metadata(self, movie_item):
        """Return the provider metadata of a movie."""
        return {
            "title": movie_item.title,
            "image": movie_item.image,
            "max_progress": 1,
            "related": {},
        }

    def test_media_consumption_history_post_adds_a_consumption(self):
        """Each POST should add a new consumption instead of updating the last."""
        created = self._post_manual(
            MediaTypes.MOVIE.value,
            {"title": "Rewatched Movie", "status": 3},
        ).json()
        media_id = created["item"]["media_id"]
        movie_item = Item.objects.get(media_id=media_id, source=Sources.MANUAL.value)

        with patch(
            "app.providers.services.get_media_metadata",
            return_value=self._movie_metadata(movie_item),
        ):
            for _ in range(2):
                response = self.call_api(
                    "post",
                    "api_media_consumption_history",
                    args=(MediaTypes.MOVIE.value, Sources.MANUAL.value, media_id),
                    payload={"notes": "Again"},
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["notes"], "Again")

        movies = Movie.objects.filter(item=movie_item, user=self.user1)
        self.assertEqual(movies.count(), 3)
        self.assertEqual(
            movies.filter(notes="Again", status=Status.COMPLETED.value).count(),
            2,
        )

    def test_media_consumption_history_post_defaults_to_completed(self):
        """A consumption without a status should be completed."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        movies = Movie.objects.filter(item=movie_item, user=self.user1)
        movie_count = movies.count()

        with patch(
            "app.providers.services.get_media_metadata",
            return_value=self._movie_metadata(movie_item),
        ):
            response = self.call_api(
                "post",
                "api_media_consumption_history",
                args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
                payload={"status": None, "end_date": "2025-01-02T20:00:00Z"},
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(movies.count(), movie_count + 1)
        movie = movies.get(id=response.json()["consumption_id"])
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.end_date, datetime(2025, 1, 2, 20, tzinfo=UTC))

    def test_media_consumption_history_post_empty_body_for_each_media_type(self):
        """An empty body should add a completed consumption of every media type."""
        for media_type in (
            MediaTypes.ANIME.value,
            MediaTypes.BOARDGAME.value,
            MediaTypes.BOOK.value,
            MediaTypes.COMIC.value,
            MediaTypes.GAME.value,
            MediaTypes.MANGA.value,
            MediaTypes.MOVIE.value,
        ):
            with self.subTest(media_type=media_type):
                item = self.items_by_type[media_type][0]
                model = apps.get_model("app", media_type)
                model.objects.get_or_create(item=item, user=self.user1)
                consumptions = model.objects.filter(item=item, user=self.user1)
                consumption_count = consumptions.count()

                with patch(
                    "app.providers.services.get_media_metadata",
                    return_value=self._movie_metadata(item),
                ):
                    response = self.call_api(
                        "post",
                        "api_media_consumption_history",
                        args=(media_type, item.source, item.media_id),
                        payload={},
                        headers=self.auth_headers,
                    )

                self.assertEqual(response.status_code, 201, response.content)
                self.assertEqual(consumptions.count(), consumption_count + 1)
                consumption = consumptions.get(id=response.json()["consumption_id"])
                self.assertEqual(consumption.status, Status.COMPLETED.value)

    def test_media_consumption_history_post_returns_form_errors(self):
        """The consumption should be validated by the app form."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        movie_count = Movie.objects.filter(user=self.user1).count()

        with patch(
            "app.providers.services.get_media_metadata",
            return_value=self._movie_metadata(movie_item),
        ):
            response = self.call_api(
                "post",
                "api_media_consumption_history",
                args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
                payload={
                    "start_date": "2025-01-02T20:00:00Z",
                    "end_date": "2025-01-01T20:00:00Z",
                },
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json()["errors"])
        self.assertEqual(Movie.objects.filter(user=self.user1).count(), movie_count)

    def test_media_consumption_history_post_untracked_media_returns_not_found(self):
        """A media the user doesn't track should return 404 and track nothing."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]

        response = self.call_api(
            "post",
            "api_media_consumption_history",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers2,
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Media not found or not tracked.")
        self.assertFalse(Movie.objects.filter(user=self.user2).exists())

    def test_media_consumption_history_post_rejects_tv_and_unknown_manual(self):
        """TV shows should return 400, and unknown manual media 404."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        response = self.call_api(
            "post",
            "api_media_consumption_history",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id),
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)

        response = self.call_api(
            "post",
            "api_media_consumption_history",
            args=(MediaTypes.MOVIE.value, Sources.MANUAL.value, str(UUID(int=1))),
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 404)

    def test_media_consumption_entry_detail_delete_removes_history_entry(self):
        """Entry-detail DELETE should remove an existing consumption row."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        consumption_id = self.movie_medias[0].id
        response = self.call_api(
            "delete",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                consumption_id,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 204)

        get_response = self.call_api(
            "get",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                consumption_id,
            ),
            headers=self.auth_headers,
        )
        self.assertEqual(get_response.status_code, 404)

    def test_media_consumption_entry_detail_get_returns_expected_structure(self):
        """Entry-detail endpoint should return a complete serialized payload."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        consumption_id = self.movie_medias[0].id
        response = self.call_api(
            "get",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                consumption_id,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_consumption_structure(self, payload)

    def test_media_consumption_entry_detail_get_preserves_actual_progress(self):
        """Entry-detail endpoint should return the stored non-binary progress value."""
        game_item = self.items_by_type[MediaTypes.GAME.value][0]
        game_media = self.game_medias[0]
        game_media.progress = 120
        game_media.status = Status.IN_PROGRESS.value
        game_media.save(update_fields=["progress", "status"])

        response = self.call_api(
            "get",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.GAME.value,
                game_item.source,
                game_item.media_id,
                game_media.id,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_consumption_structure(self, payload)
        self.assertEqual(payload["progress"], 120)
        self.assertEqual(payload["status"], 1)

    def test_updates_are_validated_like_the_web_forms(self):
        """Media and history PATCH should apply the rules of the app forms."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        game_item = self.items_by_type[MediaTypes.GAME.value][0]
        score = self.movie_medias[0].score
        cases = (
            (
                "api_media_detail",
                (MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
                {"score": 7.25},
                {"score": ["Ensure that there are no more than 1 decimal place."]},
            ),
            (
                "api_media_consumption_entry_detail",
                (
                    MediaTypes.MOVIE.value,
                    movie_item.source,
                    movie_item.media_id,
                    self.movie_medias[0].id,
                ),
                {"score": 11},
                {"score": ["Ensure this value is less than or equal to 10."]},
            ),
            (
                "api_media_detail",
                (MediaTypes.GAME.value, game_item.source, game_item.media_id),
                {"progress": -5},
                {"progress": ["Ensure this value is greater than or equal to 0."]},
            ),
        )
        for url_name, args, payload, errors in cases:
            with self.subTest(url_name=url_name, payload=payload):
                response = self.call_api(
                    "patch",
                    url_name,
                    args=args,
                    payload=payload,
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["errors"], errors)

        self.movie_medias[0].refresh_from_db()
        self.assertEqual(self.movie_medias[0].score, score)

    def test_media_consumption_entry_detail_invalid_type_methods(self):
        """Entry-detail endpoints should reject unsupported media types."""
        for method in ["get", "patch", "delete"]:
            response = self.call_api(
                method,
                "api_media_consumption_entry_detail",
                args=("invalid", "tmdb", 501, 1),
                payload={"notes": "x"} if method == "patch" else None,
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 400)

    def test_media_consumption_entry_detail_invalid_media_id_methods(self):
        """Entry-detail endpoints should return not found for unknown media ids."""
        for method in ["get", "patch", "delete"]:
            response = self.call_api(
                method,
                "api_media_consumption_entry_detail",
                args=(MediaTypes.MOVIE.value, "tmdb", 999999, 1),
                payload={"notes": "x"} if method == "patch" else None,
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 404)

    def test_media_consumption_entry_detail_invalid_consumption_id_methods(self):
        """Entry-detail endpoints return not found for unknown consumption ids."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        invalid_consumption_id = 999999

        for method in ["get", "patch", "delete"]:
            response = self.call_api(
                method,
                "api_media_consumption_entry_detail",
                args=(
                    MediaTypes.MOVIE.value,
                    movie_item.source,
                    movie_item.media_id,
                    invalid_consumption_id,
                ),
                payload={"notes": "x"} if method == "patch" else None,
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 404)

    def test_media_consumption_entry_detail_patch_updates_history_entry(self):
        """Entry-detail PATCH should persist valid updates."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        consumption_id = self.movie_medias[0].id
        response = self.call_api(
            "patch",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                consumption_id,
            ),
            payload={"notes": "updated-from-test"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_consumption_structure(self, payload)
        self.assertEqual(payload["notes"], "updated-from-test")

    def test_media_consumption_patch_rejects_end_date_before_stored_start_date(self):
        """History PATCH should validate end_date against the stored start_date."""
        movie = self.movie_medias[0]
        movie.start_date = datetime(2024, 6, 1, tzinfo=UTC)
        movie.save(update_fields=["start_date"])

        response = self.call_api(
            "patch",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie.item.source,
                movie.item.media_id,
                movie.id,
            ),
            payload={"end_date": "2024-01-01"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json()["errors"])
        movie.refresh_from_db()
        self.assertIsNone(movie.end_date)

    def test_media_consumption_entry_detail_patch_accepts_datetime_strings(self):
        """Entry-detail PATCH should accept ISO datetime values for date fields."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        consumption_id = self.movie_medias[0].id
        response = self.call_api(
            "patch",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                consumption_id,
            ),
            payload={
                "start_date": "2023-10-01T00:00:00Z",
                "end_date": "2023-10-02T15:30:00Z",
            },
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_consumption_structure(self, payload)
        self.assertTrue(payload["start_date"].startswith("2023-10-01T00:00:00"))
        self.assertTrue(payload["end_date"].startswith("2023-10-02T15:30:00"))

    def test_media_consumption_patch_uses_server_timezone_for_naive_dates(self):
        """Entry-detail PATCH should parse naive dates in the server timezone."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        movie_media = self.movie_medias[0]
        with timezone.override("America/New_York"):
            response = self.call_api(
                "patch",
                "api_media_consumption_entry_detail",
                args=(
                    MediaTypes.MOVIE.value,
                    movie_item.source,
                    movie_item.media_id,
                    movie_media.id,
                ),
                payload={
                    "start_date": "2026-03-10",
                    "end_date": "2026-03-10T10:00:00",
                },
                headers=self.auth_headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["start_date"], "2026-03-10T04:00:00Z")
        self.assertEqual(response.json()["end_date"], "2026-03-10T14:00:00Z")
        movie_media.refresh_from_db()
        self.assertEqual(movie_media.start_date, datetime(2026, 3, 10, 4, tzinfo=UTC))
        self.assertEqual(movie_media.end_date, datetime(2026, 3, 10, 14, tzinfo=UTC))

    def test_media_consumption_entry_detail_patch_invalid_payload_returns_bad_request(
        self,
    ):
        """Entry-detail PATCH should reject invalid payload values."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        consumption_id = self.movie_medias[0].id
        response = self.call_api(
            "patch",
            "api_media_consumption_entry_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                consumption_id,
            ),
            payload={"end_date": "invalid-date"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_lists_get_returns_lists(self):
        """Media list relation endpoint should return associated lists."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]

        response = self.call_api(
            "get",
            "api_media_lists",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("results", payload)
        self.assertEqual(len(payload["results"]), 1)
        for item in payload["results"]:
            check_minimized_lists_structure(self, item)

    def test_media_lists_get_invalid_media_id_returns_empty_results(self):
        """Media list relation endpoint return empty results for unknown media."""
        response = self.call_api(
            "get",
            "api_media_lists",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["results"], [])

    def test_media_lists_invalid_type_methods(self):
        """Media list relation endpoints should reject unsupported media types."""
        get_response = self.call_api(
            "get",
            "api_media_lists",
            args=("invalid", "tmdb", 501),
            headers=self.auth_headers,
        )
        self.assertEqual(get_response.status_code, 400)

        list_id = self.lists_by_name["favorites"].id
        put_response = self.call_api(
            "put",
            "api_media_list_detail",
            args=("invalid", "tmdb", 501, list_id),
            payload={},
            headers=self.auth_headers,
        )
        self.assertEqual(put_response.status_code, 400)

        delete_response = self.call_api(
            "delete",
            "api_media_list_detail",
            args=("invalid", "tmdb", 501, list_id),
            headers=self.auth_headers,
        )
        self.assertEqual(delete_response.status_code, 400)

    def test_media_list_detail_delete_removes_media_from_list(self):
        """Media list detail DELETE should remove media from an existing list."""
        list_id = self.lists_by_name["favorites"].id
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]

        response = self.call_api(
            "delete",
            "api_media_list_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                list_id,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 204)
        get_response = self.call_api(
            "get",
            "api_media_lists",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(get_response.json()["results"], [])

    def test_media_list_detail_delete_invalid_media_id_returns_not_found(self):
        """Media list detail DELETE should reject unknown media ids."""
        list_id = self.lists_by_name["favorites"].id
        response = self.call_api(
            "delete",
            "api_media_list_detail",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999, list_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_media_list_detail_delete_invalid_list_id_returns_not_found(self):
        """Media list detail DELETE should reject unknown list ids."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "delete",
            "api_media_list_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                999999,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_media_list_detail_put_adds_media_to_list(self):
        """Media list detail PUT should add media when missing from list."""
        list_id = self.lists_by_name["favorites"].id
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][1]

        response = self.call_api(
            "put",
            "api_media_list_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                list_id,
            ),
            payload={},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        get_response = self.call_api(
            "get",
            "api_media_lists",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )
        self.assertEqual(get_response.status_code, 200)
        payload = get_response.json()
        self.assertIn("results", payload)
        for item in payload["results"]:
            check_minimized_lists_structure(self, item)
            self.assertEqual(item["list_id"], list_id)

    def test_media_list_detail_put_numbers_the_list_item(self):
        """Media added to a list should be reachable from the list items route."""
        list_id = self.lists_by_name["favorites"].id
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][1]

        response = self.call_api(
            "put",
            "api_media_list_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                list_id,
            ),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        (membership,) = [
            entry for entry in response.json() if entry["list_id"] == list_id
        ]
        self.assertIsNotNone(membership["list_item_id"])

        delete_response = self.call_api(
            "delete",
            "api_list_item_detail",
            args=(list_id, membership["list_item_id"]),
            headers=self.auth_headers,
        )
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(
            self.lists_by_name["favorites"].items.filter(id=movie_item.id).exists()
        )

    def test_media_list_detail_put_invalid_media_id_returns_not_found(self):
        """Media list detail PUT should reject unknown media ids."""
        list_id = self.lists_by_name["favorites"].id
        response = self.call_api(
            "put",
            "api_media_list_detail",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999, list_id),
            payload={},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    def test_media_list_detail_put_invalid_list_id_returns_not_found(self):
        """Media list detail PUT should reject unknown list ids."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][1]
        response = self.call_api(
            "put",
            "api_media_list_detail",
            args=(
                MediaTypes.MOVIE.value,
                movie_item.source,
                movie_item.media_id,
                999999,
            ),
            payload={},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 404)

    @patch("app.providers.services.get_media_metadata")
    def test_media_recommendations_returns_related_items(self, mock_metadata):
        """Recommendations endpoint should return provider recommendations."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        recommended_item = self.items_by_type[MediaTypes.MOVIE.value][1]
        mock_metadata.return_value = {
            "related": {
                "recommendations": [
                    {
                        "media_id": recommended_item.media_id,
                        "source": recommended_item.source,
                        "media_type": recommended_item.media_type,
                        "title": recommended_item.title,
                        "image": recommended_item.image,
                    },
                ],
            },
        }

        response = self.call_api(
            "get",
            "api_media_recommendations",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["media_id"], recommended_item.media_id)
        self.assertEqual(payload[0]["title"], recommended_item.title)

    @patch("app.providers.services.get_media_metadata")
    def test_media_recommendations_returns_string_media_ids(self, mock_metadata):
        """Recommendations should return string media ids like the other endpoints."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {
            "related": {
                "recommendations": [
                    {
                        "media_id": 167,
                        "source": Sources.TMDB.value,
                        "media_type": MediaTypes.MOVIE.value,
                        "title": "La Femme Nikita",
                        "image": None,
                    },
                ],
            },
        }

        response = self.call_api(
            "get",
            "api_media_recommendations",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["media_id"], "167")

    def test_media_recommendations_invalid_type_returns_bad_request(self):
        """Recommendations endpoint should reject unsupported media types."""
        response = self.call_api(
            "get",
            "api_media_recommendations",
            args=("invalid", "tmdb", 501),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_media_recommendations_invalid_media_id_returns_internal_server_error(
        self,
        _mock_metadata,
    ):
        """Recommendations endpoint should surface provider lookup failures."""
        response = self.call_api(
            "get",
            "api_media_recommendations",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    @patch("app.providers.services.get_media_metadata")
    def test_media_seasons_get_returns_expected_structure(self, mock_metadata):
        """Media seasons endpoint should return paginated media payload."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        mock_metadata.return_value = {
            "related": {
                "seasons": [
                    {
                        "season_number": 1,
                        "season_title": "Season 1",
                        "image": "https://example.com/season-1.jpg",
                    },
                    {
                        "season_number": 2,
                        "season_title": "Season 2",
                        "image": "https://example.com/season-2.jpg",
                    },
                ],
            },
        }

        response = self.call_api(
            "get",
            "api_media_seasons",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pagination", payload)
        check_pagination_structure(
            self,
            payload["pagination"],
            total=2,
            limit=20,
            offset=0,
        )
        self.assertIn("results", payload)
        self.assertEqual(len(payload["results"]), 2)
        for item in payload["results"]:
            check_media_structure(self, item)

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_tv_marks_tracked_related_seasons(self, mock_metadata):
        """TV detail should flag the user's tracked seasons in related.seasons."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        mock_metadata.return_value = {
            "media_id": tv_item.media_id,
            "source": tv_item.source,
            "media_type": MediaTypes.TV.value,
            "title": tv_item.title,
            "related": {
                "seasons": [
                    {"season_number": number, "season_title": f"Season {number}"}
                    for number in (1, 2, 4)
                ],
            },
        }

        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        seasons = response.json()["related"]["seasons"]
        tracked_by_number = {
            season["item"]["season_number"]: season["tracked"] for season in seasons
        }
        self.assertEqual(tracked_by_number, {1: True, 2: True, 4: False})

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_patch_tv_returns_the_detail_of_get(self, mock_metadata):
        """TV detail PATCH should respond with the tracked seasons, like GET."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        mock_metadata.side_effect = lambda *_args, **_kwargs: {
            "media_id": tv_item.media_id,
            "source": tv_item.source,
            "media_type": MediaTypes.TV.value,
            "title": tv_item.title,
            "related": {
                "seasons": [
                    {"season_number": number, "season_title": f"Season {number}"}
                    for number in (1, 2, 4)
                ],
            },
        }
        args = (MediaTypes.TV.value, tv_item.source, tv_item.media_id)

        patch_response = self.call_api(
            "patch",
            "api_media_detail",
            args=args,
            payload={"notes": "Updated"},
            headers=self.auth_headers,
        )
        get_response = self.call_api(
            "get",
            "api_media_detail",
            args=args,
            headers=self.auth_headers,
        )

        self.assertEqual(patch_response.status_code, 200)
        seasons = patch_response.json()["related"]["seasons"]
        tracked_by_number = {
            season["item"]["season_number"]: season["tracked"] for season in seasons
        }
        self.assertEqual(tracked_by_number, {1: True, 2: True, 4: False})
        self.assertEqual(patch_response.json(), get_response.json())

    def test_media_seasons_invalid_type_returns_bad_request(self):
        """Media seasons endpoint should reject non-tv media types."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "get",
            "api_media_seasons",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_media_seasons_invalid_media_id_returns_internal_server_error(
        self,
        _mock_metadata,
    ):
        """Media seasons endpoint should surface provider lookup failures."""
        response = self.call_api(
            "get",
            "api_media_seasons",
            args=(MediaTypes.TV.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    @patch("app.providers.services.get_media_metadata")
    def test_media_sync_returns_ok_and_updates_item(self, mock_metadata):
        """Sync endpoint should refresh metadata and return OK."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {
            "title": "Movie 1 Synced",
            "image": "https://example.com/movie-1-synced.jpg",
        }

        response = self.call_api(
            "post",
            "api_media_sync",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("Metadata synced successfully", payload["detail"])

        movie_item.refresh_from_db()
        self.assertEqual(movie_item.title, "Movie 1 Synced")
        self.assertEqual(movie_item.image, "https://example.com/movie-1-synced.jpg")

    def test_media_sync_rate_limit_returns_seconds_to_wait(self):
        """A sync right after another should say how many seconds to wait."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        cache_key = (
            f"{movie_item.source}_{MediaTypes.MOVIE.value}_{movie_item.media_id}"
        )
        # The providers cache the metadata with the default timeout, which is
        # CACHE_TIMEOUT outside of the tests
        cache.set(cache_key, {"title": movie_item.title}, settings.CACHE_TIMEOUT)
        self.addCleanup(cache.delete, cache_key)

        response = self.call_api(
            "post",
            "api_media_sync",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 429)
        self.assertIn(int(response["Retry-After"]), range(1, SYNC_COOLDOWN + 1))

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_media_sync_invalid_media_id_returns_internal_server_error(
        self, _mock_metadata
    ):
        """Sync endpoint should surface provider lookup failures."""
        response = self.call_api(
            "post",
            "api_media_sync",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    def test_media_sync_invalid_type_returns_bad_request(self):
        """Sync endpoint should reject unsupported media types."""
        response = self.call_api(
            "post",
            "api_media_sync",
            args=("invalid", "tmdb", 501),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_sync_rejects_manual_source(self):
        """Sync endpoint should reject manual items."""
        response = self.call_api(
            "post",
            "api_media_sync",
            args=(MediaTypes.MOVIE.value, Sources.MANUAL.value, 701),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_updated_desc_keeps_unwatched_media_last(self):
        """Media never progressed should come last when sorting by updated."""
        unwatched = self.create_unwatched_tv()
        # Watch the episodes of one tracked show, the others have none watched
        Episode.objects.filter(related_season__user=self.user1).update(
            end_date=timezone.now(),
        )

        for url_name, args in (
            ("api_media_list", ()),
            ("api_media_type_list", (MediaTypes.TV.value,)),
        ):
            for sort in ("updated_desc", "updated_asc"):
                response = self.call_api(
                    "get",
                    url_name,
                    args=args,
                    params={"sort": sort, "limit": 200},
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 200, (url_name, sort))
                results = response.json()["results"]
                dates = [media["progressed_at"] for media in results]
                # Media with a date come first, in the requested order
                dated = [date for date in dates if date is not None]
                self.assertTrue(dated, (url_name, sort))
                self.assertEqual(dates[: len(dated)], dated, (url_name, sort))
                self.assertEqual(
                    dated,
                    sorted(dated, reverse=sort.endswith("desc")),
                    (url_name, sort),
                )
                media_ids = [media["item"]["media_id"] for media in results]
                self.assertGreaterEqual(
                    media_ids.index(unwatched.media_id),
                    len(dated),
                    (url_name, sort),
                )

    def test_media_type_list_post_provider_season_episode_require_numbers(self):
        """Provider seasons and episodes should require their numbers."""
        cases = (
            (MediaTypes.SEASON.value, {}),
            (MediaTypes.EPISODE.value, {"season_number": 1}),
            (MediaTypes.EPISODE.value, {"episode_number": 1}),
        )
        for media_type, numbers in cases:
            with self.subTest(media_type=media_type, numbers=numbers):
                response = self.call_api(
                    "post",
                    "api_media_type_list",
                    args=(media_type,),
                    payload={
                        "source": Sources.TMDB.value,
                        "media_id": "1001",
                        **numbers,
                    },
                    headers=self.auth_headers,
                )

                self.assertEqual(response.status_code, 400)

    def test_media_type_list_post_provider_season(self):
        """Tracking a provider season should create it with its show."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        payload = {
            "source": tv_item.source,
            "media_id": tv_item.media_id,
            "season_number": 1,
        }

        with patch(
            "app.providers.services.get_media_metadata",
            side_effect=self._provider_season_metadata(tv_item, 1),
        ):
            response = self.call_api(
                "post",
                "api_media_type_list",
                args=(MediaTypes.SEASON.value,),
                payload=payload,
                headers=self.auth_headers2,
            )
            self.assertEqual(response.status_code, 201, response.content)

            season = Season.objects.get(
                user=self.user2,
                item__media_id=tv_item.media_id,
                item__season_number=1,
            )
            self.assertEqual(season.status, Status.PLANNING.value)
            self.assertEqual(season.related_tv.user, self.user2)

            response = self.call_api(
                "post",
                "api_media_type_list",
                args=(MediaTypes.SEASON.value,),
                payload=payload,
                headers=self.auth_headers2,
            )
            self.assertEqual(response.status_code, 409)

        self.assertEqual(Season.objects.filter(user=self.user2).count(), 1)

    def test_media_type_list_post_provider_episode_rolls_back_season(self):
        """A failed episode watch should not leave a new season behind."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]

        with (
            patch(
                "app.providers.services.get_media_metadata",
                side_effect=self._provider_season_metadata(tv_item, 1),
            ),
            patch.object(Season, "watch", side_effect=RuntimeError("boom")),
        ):
            response = self.call_api(
                "post",
                "api_media_type_list",
                args=(MediaTypes.EPISODE.value,),
                payload={
                    "source": tv_item.source,
                    "media_id": tv_item.media_id,
                    "season_number": 1,
                    "episode_number": 1,
                },
                headers=self.auth_headers2,
            )

        self.assertEqual(response.status_code, 500)
        self.assertFalse(Season.objects.filter(user=self.user2).exists())

    def test_media_type_list_post_saves_requested_status(self):
        """Media-type create endpoint should save the status sent in the body."""
        for status_value, expected in (
            (0, Status.PLANNING.value),
            (1, Status.IN_PROGRESS.value),
            (2, Status.PAUSED.value),
            (3, Status.COMPLETED.value),
            (4, Status.DROPPED.value),
        ):
            response = self.call_api(
                "post",
                "api_media_type_list",
                args=(MediaTypes.MOVIE.value,),
                payload={
                    "source": "manual",
                    "title": f"Manual Movie {status_value}",
                    "status": status_value,
                },
                headers=self.auth_headers,
            )

            self.assertEqual(response.status_code, 201, response.content)
            payload = response.json()
            self.assertEqual(payload["status"], status_value)
            movie = Movie.objects.get(
                item__media_id=payload["item"]["media_id"],
                user=self.user1,
            )
            self.assertEqual(movie.status, expected)

    def test_media_type_list_post_defaults_to_planning(self):
        """Media-type create endpoint should default to planning without status."""
        for extra in ({}, {"status": None}):
            response = self.call_api(
                "post",
                "api_media_type_list",
                args=(MediaTypes.MOVIE.value,),
                payload={
                    "source": "manual",
                    "title": f"Manual Movie {bool(extra)}",
                    **extra,
                },
                headers=self.auth_headers,
            )

            self.assertEqual(response.status_code, 201, response.content)
            movie = Movie.objects.get(
                item__media_id=response.json()["item"]["media_id"],
                user=self.user1,
            )
            self.assertEqual(movie.status, Status.PLANNING.value)

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_get_returns_external_links(self, mock_metadata):
        """Media detail GET should return the external links of the media."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {
            "media_id": movie_item.media_id,
            "source": movie_item.source,
            "media_type": MediaTypes.MOVIE.value,
            "title": movie_item.title,
            "max_progress": 1,
            "details": {},
            "related": {},
            "external_links": {
                "IMDb": "https://www.imdb.com/title/tt0133093/",
                "Letterboxd": "https://www.letterboxd.com/tmdb/603",
            },
        }

        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            payload["external_links"],
            {
                "IMDb": "https://www.imdb.com/title/tt0133093/",
                "Letterboxd": "https://www.letterboxd.com/tmdb/603",
            },
        )
        self.assertIsNone(payload["time_to_beat"])

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_get_unknown_max_progress_is_null(self, mock_metadata):
        """An unknown total should be null, not 1."""
        book_item = self.items_by_type[MediaTypes.BOOK.value][0]
        mock_metadata.return_value = {
            "media_id": book_item.media_id,
            "source": book_item.source,
            "media_type": MediaTypes.BOOK.value,
            "title": book_item.title,
            "max_progress": None,
            "details": {},
            "related": {},
        }

        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.BOOK.value, book_item.source, book_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["max_progress"])

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_get_movie_max_progress_is_one(self, mock_metadata):
        """A movie's total is always 1."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {
            "media_id": movie_item.media_id,
            "source": movie_item.source,
            "media_type": MediaTypes.MOVIE.value,
            "title": movie_item.title,
            "details": {},
            "related": {},
        }

        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["max_progress"], 1)

    @patch("app.providers.services.get_media_metadata")
    def test_media_detail_get_returns_game_time_to_beat(self, mock_metadata):
        """Media detail GET should return the time to beat of a game."""
        game_item = self.items_by_type[MediaTypes.GAME.value][0]
        mock_metadata.return_value = {
            "media_id": game_item.media_id,
            "source": game_item.source,
            "media_type": MediaTypes.GAME.value,
            "title": game_item.title,
            "max_progress": None,
            "details": {},
            "related": {},
            "time_to_beat": {"hastily": 36000, "normally": 54000},
        }

        response = self.call_api(
            "get",
            "api_media_detail",
            args=(MediaTypes.GAME.value, game_item.source, game_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            payload["time_to_beat"],
            {"hastily": 36000, "normally": 54000, "completely": None},
        )
        self.assertEqual(payload["external_links"], {})

    def test_media_detail_post_adds_new_history_entry(self):
        """Media detail POST should add a distinct entry each time (re-watch)."""
        created = self._post_manual(
            MediaTypes.MOVIE.value,
            {"title": "Rewatch Movie", "status": 3},
        ).json()
        media_id = created["item"]["media_id"]

        for _ in range(2):
            response = self.call_api(
                "post",
                "api_media_consumption_history",
                args=(MediaTypes.MOVIE.value, "manual", media_id),
                payload={"notes": "again"},
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(response.json()["notes"], "again")

        entries = Movie.objects.filter(item__media_id=media_id, user=self.user1)
        self.assertEqual(entries.count(), 3)
        self.assertEqual(entries.filter(notes="again").count(), 2)
        self.assertEqual(
            entries.filter(notes="again", status=Status.COMPLETED.value).count(),
            2,
        )

    def test_media_detail_post_untracked_media_returns_404(self):
        """Media detail POST should fail, and track nothing, if not tracked."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]

        response = self.call_api(
            "post",
            "api_media_consumption_history",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers2,
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Movie.objects.filter(user=self.user2).exists())

    def test_media_detail_post_rejects_tv_and_unknown_manual(self):
        """Media detail POST should reject tv and unknown manual media."""
        tv_item = self.items_by_type[MediaTypes.TV.value][0]
        response = self.call_api(
            "post",
            "api_media_consumption_history",
            args=(MediaTypes.TV.value, tv_item.source, tv_item.media_id),
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 400)

        response = self.call_api(
            "post",
            "api_media_consumption_history",
            args=(MediaTypes.MOVIE.value, "manual", str(UUID(int=1))),
            headers=self.auth_headers,
        )
        self.assertEqual(response.status_code, 404)

    @patch("app.providers.services.get_media_metadata")
    def test_media_providers_returns_grouped_providers(self, mock_metadata):
        """Providers endpoint should group providers into no charge and paid."""
        self.user1.watch_provider_region = "US"
        self.user1.save()
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {"providers": WATCH_PROVIDERS_RESPONSE}

        response = self.call_api(
            "get",
            "api_media_providers",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["region"], "US")
        self.assertEqual(
            payload["link"],
            "https://www.themoviedb.org/movie/1/watch?locale=US",
        )
        self.assertEqual(
            [p["provider_name"] for p in payload["no_charge"]],
            ["Tubi TV", "Netflix"],
        )
        self.assertEqual(
            [p["provider_name"] for p in payload["paid"]],
            ["Apple TV"],
        )
        self.assertEqual(
            payload["paid"][0]["image"],
            "https://image.tmdb.org/t/p/w500/apple.jpg",
        )

    @patch("app.providers.services.get_media_metadata")
    def test_media_providers_region_param_overrides_user_region(
        self,
        mock_metadata,
    ):
        """Providers endpoint should prefer the region query parameter."""
        self.user1.watch_provider_region = "US"
        self.user1.save()
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {"providers": WATCH_PROVIDERS_RESPONSE}

        response = self.call_api(
            "get",
            "api_media_providers",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            params={"region": "it"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["region"], "IT")
        self.assertIsNone(payload["link"])
        self.assertEqual(
            [p["provider_name"] for p in payload["no_charge"]],
            ["Amazon Prime Video"],
        )
        self.assertEqual(payload["paid"], [])

    @patch("app.providers.services.get_media_metadata")
    def test_media_providers_unknown_region_returns_empty_groups(
        self,
        mock_metadata,
    ):
        """Providers endpoint should return empty groups for regions without data."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        mock_metadata.return_value = {"providers": WATCH_PROVIDERS_RESPONSE}

        response = self.call_api(
            "get",
            "api_media_providers",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            params={"region": "FR"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["no_charge"], [])
        self.assertEqual(payload["paid"], [])

    def test_media_providers_without_region_returns_bad_request(self):
        """Providers endpoint should require a region when the user has none set."""
        movie_item = self.items_by_type[MediaTypes.MOVIE.value][0]
        response = self.call_api(
            "get",
            "api_media_providers",
            args=(MediaTypes.MOVIE.value, movie_item.source, movie_item.media_id),
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 400)

    def test_media_providers_unsupported_media_type_returns_bad_request(self):
        """Providers endpoint should reject media types without watch providers."""
        requests = [
            ("invalid", "tmdb", 1),
            (MediaTypes.ANIME.value, "mal", 1),
            (MediaTypes.MOVIE.value, "manual", 1),
        ]

        for args in requests:
            response = self.call_api(
                "get",
                "api_media_providers",
                args=args,
                params={"region": "US"},
                headers=self.auth_headers,
            )
            self.assertEqual(response.status_code, 400)

    @patch("app.providers.services.get_media_metadata", side_effect=Exception("boom"))
    def test_media_providers_invalid_media_id_returns_internal_server_error(
        self,
        _mock_metadata,
    ):
        """Providers endpoint should surface provider lookup failures."""
        response = self.call_api(
            "get",
            "api_media_providers",
            args=(MediaTypes.MOVIE.value, "tmdb", 999999),
            params={"region": "US"},
            headers=self.auth_headers,
        )

        self.assertEqual(response.status_code, 500)

    def create_unwatched_tv(self):
        """Track a new tv show without any watched episode."""
        item = Item.objects.create(
            media_id="9999",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Unwatched Show",
            image="https://example.com/unwatched.jpg",
        )
        TV.objects.create(item=item, user=self.user1, status=Status.PLANNING.value)
        return item

    def _provider_season_metadata(self, tv_item, season_number, episode_count=2):
        """Return a metadata side effect for a provider season."""
        season_metadata = self.build_episode_metadata(
            tv_item=tv_item,
            season_number=season_number,
            episode_number=1,
            title=tv_item.title,
            image=tv_item.image,
        )
        first = season_metadata["episodes"][0]
        season_metadata["episodes"] = [
            {**first, "episode_number": number}
            for number in range(1, episode_count + 1)
        ]
        season_metadata["details"] = {"seasons": 1}

        def _side_effect(media_type, *_args, **_kwargs):
            if media_type == "tv_with_seasons":
                return {
                    f"season/{season_number}": season_metadata,
                    "related": {"seasons": [{"season_number": season_number}]},
                }
            return season_metadata

        return _side_effect
