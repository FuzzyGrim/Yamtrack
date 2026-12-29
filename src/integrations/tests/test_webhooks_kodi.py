import json

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from app.models import TV, Episode, Item, MediaTypes, Movie, Season, Status
from integrations.webhooks.kodi import KodiWebhookProcessor


class KodiWebhookTests(TestCase):
    """Tests for Kodi webhook."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()
        self.credentials = {"username": "testuser", "token": "test-token"}
        self.user = get_user_model().objects.create_superuser(**self.credentials)
        self.url = reverse("kodi_webhook", kwargs={"token": "test-token"})

    def test_invalid_token(self):
        """Test webhook with invalid token returns 401."""
        url = reverse("kodi_webhook", kwargs={"token": "invalid-token"})
        response = self.client.post(url, data={}, content_type="application/json")
        self.assertEqual(response.status_code, 401)

    def test_missing_payload(self):
        """Test webhook returns 400 when the body is empty."""
        response = self.client.post(
            self.url,
            data="",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_invalid_json_payload(self):
        """Test webhook returns 400 when invalid JSON is sent."""
        response = self.client.post(
            self.url,
            data="not-valid-json{",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.content.decode(), "Invalid JSON payload")

    def test_tv_episode_uses_show_tmdb_id_fallback(self):
        """Test episodes with only TMDB IDs resolve through the show."""
        payload = {
            "event": "end",
            "title": "Pilot",
            "mediaType": "episode",
            "uniqueIds": {"tmdb": "62085"},
            "progress": {"time": 3480, "percent": 100},
            "tvShowTitle": "Breaking Bad",
            "season": 1,
            "episode": 1,
            "tvShowUniqueIds": {"tmdb": "1396"},
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        episode = Episode.objects.get(
            item__media_id="1396",
            item__season_number=1,
            item__episode_number=1,
            related_season__user=self.user,
        )
        self.assertIsNotNone(episode.end_date)

    def test_is_played(self):
        """Test the watched threshold for each event and progress value."""
        cases = [
            ({"event": "end"}, True),
            ({"event": "stop", "progress": {"percent": 80}}, True),
            ({"event": "stop", "progress": {"percent": 79.9}}, False),
            ({"event": "stop", "progress": {"percent": None}}, False),
            ({"event": "stop"}, False),
            ({"event": "start", "progress": {"percent": 95}}, False),
        ]
        for payload, expected in cases:
            with self.subTest(payload=payload):
                self.assertIs(KodiWebhookProcessor()._is_played(payload), expected)

    def test_tv_episode_start_event(self):
        """Test webhook handles TV episode start playback event."""
        payload = {
            "event": "start",
            "dbId": 11328,
            "title": "The Pilot",
            "mediaType": "episode",
            "year": 1994,
            "uniqueIds": {"imdb": "tt0583459", "tvdb": "303821"},
            "duration": 2172,
            "progress": {"time": 0, "percent": 0.0},
            "tvShowTitle": "Friends",
            "season": 1,
            "episode": 1,
            "firstAired": "1994-09-22",
            "tvShowUniqueIds": {"imdb": "tt0108778", "tvdb": "79168"},
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify objects were created
        tv_item = Item.objects.get(media_type=MediaTypes.TV.value, media_id="1668")
        self.assertEqual(tv_item.title, "Friends")

        tv = TV.objects.get(item=tv_item, user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)

        season = Season.objects.get(
            item__media_id="1668",
            item__season_number=1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

        episodes = Episode.objects.filter(
            item__media_id="1668",
            item__season_number=1,
            item__episode_number=1,
        )
        self.assertFalse(episodes)

    def test_tv_episode_stop_event_pre_threshold(self):
        """Test webhook handles TV episode stop playback event before the threshold."""
        payload = {
            "event": "stop",
            "dbId": 11328,
            "title": "The Pilot",
            "mediaType": "episode",
            "year": 1994,
            "uniqueIds": {"imdb": "tt0583459", "tvdb": "303821"},
            "duration": 2172,
            "progress": {"time": 1123, "percent": 51.703499079},
            "tvShowTitle": "Friends",
            "season": 1,
            "episode": 1,
            "firstAired": "1994-09-22",
            "tvShowUniqueIds": {"imdb": "tt0108778", "tvdb": "79168"},
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify objects were created
        tv_item = Item.objects.get(media_type=MediaTypes.TV.value, media_id="1668")
        self.assertEqual(tv_item.title, "Friends")

        tv = TV.objects.get(item=tv_item, user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)

        season = Season.objects.get(
            item__media_id="1668",
            item__season_number=1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

        episodes = Episode.objects.filter(
            item__media_id="1668",
            item__season_number=1,
            item__episode_number=1,
        )
        self.assertFalse(episodes)

    def test_tv_episode_stop_event_post_threshold(self):
        """Test webhook handles TV episode stop playback event after the threshold."""
        payload = {
            "event": "stop",
            "dbId": 11328,
            "title": "The Pilot",
            "mediaType": "episode",
            "year": 1994,
            "uniqueIds": {"imdb": "tt0583459", "tvdb": "303821"},
            "duration": 2172,
            "progress": {"time": 1801, "percent": 82.91896869244935},
            "tvShowTitle": "Friends",
            "season": 1,
            "episode": 1,
            "firstAired": "1994-09-22",
            "tvShowUniqueIds": {"imdb": "tt0108778", "tvdb": "79168"},
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify objects were created
        tv_item = Item.objects.get(media_type=MediaTypes.TV.value, media_id="1668")
        self.assertEqual(tv_item.title, "Friends")

        tv = TV.objects.get(item=tv_item, user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)

        season = Season.objects.get(
            item__media_id="1668",
            item__season_number=1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

        episodes = Episode.objects.filter(
            item__media_id="1668",
            item__season_number=1,
            item__episode_number=1,
        )
        self.assertTrue(episodes)
        self.assertEqual(episodes.count(), 1)
        episode = episodes[0]
        self.assertIsNotNone(episode.end_date)

    def test_tv_episode_repeat_stop_events_post_threshold(self):
        """Test repeated stop events only record the episode once."""
        payload = {
            "event": "stop",
            "dbId": 11328,
            "title": "The Pilot",
            "mediaType": "episode",
            "year": 1994,
            "uniqueIds": {"imdb": "tt0583459", "tvdb": "303821"},
            "duration": 2172,
            "progress": {"time": 1801, "percent": 82.91896869244935},
            "tvShowTitle": "Friends",
            "season": 1,
            "episode": 1,
            "firstAired": "1994-09-22",
            "tvShowUniqueIds": {"imdb": "tt0108778", "tvdb": "79168"},
        }

        # First watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Second watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify objects were created
        tv_item = Item.objects.get(media_type=MediaTypes.TV.value, media_id="1668")
        self.assertEqual(tv_item.title, "Friends")

        tv = TV.objects.get(item=tv_item, user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)

        season = Season.objects.get(
            item__media_id="1668",
            item__season_number=1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

        episodes = Episode.objects.filter(
            item__media_id="1668",
            item__season_number=1,
            item__episode_number=1,
        )
        self.assertTrue(episodes)
        self.assertEqual(episodes.count(), 1)
        episode = episodes[0]
        self.assertIsNotNone(episode.end_date)

        history = episode.history.all()
        self.assertTrue(history)

        self.assertEqual(history.count(), 1)
        self.assertIsNotNone(history[0].end_date)

    def test_tv_episode_end_event(self):
        """Test webhook handles TV episode end playback event."""
        payload = {
            "event": "end",
            "dbId": 11328,
            "title": "The Pilot",
            "mediaType": "episode",
            "year": 1994,
            "uniqueIds": {"imdb": "tt0583459", "tvdb": "303821"},
            "duration": 2172,
            "progress": {"time": 2172, "percent": 100},
            "tvShowTitle": "Friends",
            "season": 1,
            "episode": 1,
            "firstAired": "1994-09-22",
            "tvShowUniqueIds": {"imdb": "tt0108778", "tvdb": "79168"},
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify objects were created
        tv_item = Item.objects.get(media_type=MediaTypes.TV.value, media_id="1668")
        self.assertEqual(tv_item.title, "Friends")

        tv = TV.objects.get(item=tv_item, user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)

        season = Season.objects.get(
            item__media_id="1668",
            item__season_number=1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

        episodes = Episode.objects.filter(
            item__media_id="1668",
            item__season_number=1,
            item__episode_number=1,
        )
        self.assertTrue(episodes)
        self.assertEqual(episodes.count(), 1)
        episode = episodes[0]
        self.assertIsNotNone(episode.end_date)

    def test_tv_episode_repeat_end_events(self):
        """Test repeated end events only record the episode once."""
        payload = {
            "event": "end",
            "dbId": 11328,
            "title": "The Pilot",
            "mediaType": "episode",
            "year": 1994,
            "uniqueIds": {"imdb": "tt0583459", "tvdb": "303821"},
            "duration": 2172,
            "progress": {"time": 2172, "percent": 100},
            "tvShowTitle": "Friends",
            "season": 1,
            "episode": 1,
            "firstAired": "1994-09-22",
            "tvShowUniqueIds": {"imdb": "tt0108778", "tvdb": "79168"},
        }

        # First watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Second watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify objects were created
        tv_item = Item.objects.get(media_type=MediaTypes.TV.value, media_id="1668")
        self.assertEqual(tv_item.title, "Friends")

        tv = TV.objects.get(item=tv_item, user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)

        season = Season.objects.get(
            item__media_id="1668",
            item__season_number=1,
        )
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

        episodes = Episode.objects.filter(
            item__media_id="1668",
            item__season_number=1,
            item__episode_number=1,
        )
        self.assertTrue(episodes)
        self.assertEqual(episodes.count(), 1)
        episode = episodes[0]
        self.assertIsNotNone(episode.end_date)

        history = episode.history.all()
        self.assertTrue(history)

        self.assertEqual(history.count(), 1)
        self.assertIsNotNone(history[0].end_date)

    def test_movie_start_event(self):
        """Test webhook handles movie start event."""
        payload = {
            "event": "start",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 0, "percent": 0.0},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify movie was created and marked as in progress
        movie = Movie.objects.get(
            item__media_id="603",
            user=self.user,
        )
        self.assertEqual(movie.status, Status.IN_PROGRESS.value)
        self.assertEqual(movie.progress, 0)

    def test_movie_stop_event_pre_threshold(self):
        """Test webhook handles movie stop pre threshold."""
        payload = {
            "event": "stop",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 3123, "percent": 46.3078292},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify movie was created and marked as in progress
        movie = Movie.objects.get(
            item__media_id="603",
            user=self.user,
        )
        self.assertEqual(movie.status, Status.IN_PROGRESS.value)
        self.assertEqual(movie.progress, 0)

    def test_movie_stop_event_post_threshold(self):
        """Test webhook handles movie stop post threshold."""
        payload = {
            "event": "stop",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6123, "percent": 90.7918149},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify movie was created and marked as completed
        movie = Movie.objects.get(
            item__media_id="603",
            user=self.user,
        )
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)

    def test_movie_repeat_stop_events_post_threshold(self):
        """Test webhook handles multiple movie stop post threshold."""
        payload = {
            "event": "stop",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6123, "percent": 90.7918149},
            "premiered": "1999-03-31",
        }

        # First watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Second watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify movie was created and marked as completed
        movie = Movie.objects.filter(item__media_id="603")
        self.assertEqual(movie.count(), 2)
        self.assertEqual(movie[0].status, Status.COMPLETED.value)
        self.assertEqual(movie[1].status, Status.COMPLETED.value)

    def test_movie_end_event(self):
        """Test webhook handles movie end event."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6744, "percent": 100.0},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify movie was created and marked as completed
        movie = Movie.objects.get(
            item__media_id="603",
            user=self.user,
        )
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)

    def test_movie_repeat_end_events(self):
        """Test webhook handles multiple movie end events."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6744, "percent": 100.0},
            "premiered": "1999-03-31",
        }

        # First watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Second watch
        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        # Verify movie was created and marked as completed
        movie = Movie.objects.filter(item__media_id="603")
        self.assertEqual(movie.count(), 2)
        self.assertEqual(movie[0].status, Status.COMPLETED.value)
        self.assertEqual(movie[1].status, Status.COMPLETED.value)

    def test_ignored_event_types(self):
        """Test webhook ignores irrelevant event types."""
        payload = {
            "event": "somethingelse",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6738, "percent": 99.91103202846975},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Movie.objects.count(), 0)

    def test_ignored_media_types(self):
        """Test webhook ignores unsupported media types."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "somethingelse",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6738, "percent": 99.91103202846975},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Movie.objects.count(), 0)

    def test_missing_tmdb_id(self):
        """Test webhook handles missing TMDB ID gracefully."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {},
            "duration": 6744,
            "progress": {"time": 6738, "percent": 99.91103202846975},
            "premiered": "1999-03-31",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Movie.objects.count(), 0)

    def test_extract_external_ids(self):
        """Test extracting external IDs from uniqueIds payload."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {"imdb": "tt0133093", "tmdb": "603"},
            "duration": 6744,
            "progress": {"time": 6738, "percent": 99.91103202846975},
            "premiered": "1999-03-31",
        }

        expected = {
            "tmdb_id": "603",
            "imdb_id": "tt0133093",
            "tvdb_id": None,
            "tmdb_show_id": None,
        }

        result = KodiWebhookProcessor()._extract_external_ids(payload)
        self.assertEqual(result, expected)

    def test_extract_external_ids_empty(self):
        """Test handling empty uniqueIds payload."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "uniqueIds": {},
            "duration": 6744,
            "progress": {"time": 6738, "percent": 99.91103202846975},
            "premiered": "1999-03-31",
        }

        expected = {
            "tmdb_id": None,
            "imdb_id": None,
            "tvdb_id": None,
            "tmdb_show_id": None,
        }

        result = KodiWebhookProcessor()._extract_external_ids(payload)
        self.assertEqual(result, expected)

    def test_extract_external_ids_missing(self):
        """Test handling missing uniqueIds."""
        payload = {
            "event": "end",
            "dbId": 593,
            "title": "The Matrix",
            "mediaType": "movie",
            "year": 1999,
            "duration": 6744,
            "progress": {"time": 6738, "percent": 99.91103202846975},
            "premiered": "1999-03-31",
        }

        expected = {
            "tmdb_id": None,
            "imdb_id": None,
            "tvdb_id": None,
            "tmdb_show_id": None,
        }

        result = KodiWebhookProcessor()._extract_external_ids(payload)
        self.assertEqual(result, expected)

    def test_get_episode_number(self):
        """Test extracting episode number from Kodi payload."""
        payload = {
            "episode": 7,
        }

        result = KodiWebhookProcessor()._get_episode_number(payload)

        self.assertEqual(result, 7)

    def test_get_season_number(self):
        """Test extracting season number from Kodi payload."""
        result = KodiWebhookProcessor()._get_season_number({"season": 3})

        self.assertEqual(result, 3)
