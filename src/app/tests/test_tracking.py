from datetime import UTC, datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from app import tracking
from app.models import TV, Episode, Item, MediaTypes, Season, Sources, Status


@patch("app.providers.services.get_media_metadata")
class GetOrCreateItemTests(TestCase):
    """Test the creation of the items of provider media."""

    def test_creates_the_item_from_the_metadata(self, mock_metadata):
        """A missing item should be created with the provider title and image."""
        mock_metadata.return_value = {
            "title": "Movie",
            "image": "https://example.com/movie.jpg",
        }

        item = tracking.get_or_create_item(
            MediaTypes.MOVIE.value,
            "1",
            Sources.TMDB.value,
        )

        self.assertEqual(item.title, "Movie")
        self.assertEqual(item.image, "https://example.com/movie.jpg")
        mock_metadata.assert_called_once_with(
            MediaTypes.MOVIE.value,
            "1",
            Sources.TMDB.value,
            [None],
        )

    def test_returns_the_existing_item(self, mock_metadata):
        """An existing item should be returned as it is."""
        existing = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            season_number=2,
            title="Stored title",
            image="https://example.com/stored.jpg",
        )
        mock_metadata.return_value = {
            "title": "Provider title",
            "image": "https://example.com/provider.jpg",
        }

        item = tracking.get_or_create_item(
            MediaTypes.SEASON.value,
            "1",
            Sources.TMDB.value,
            2,
        )

        self.assertEqual(item, existing)
        self.assertEqual(item.title, "Stored title")


@patch("app.models.Item.fetch_releases")
class WatchEpisodeTests(TestCase):
    """Test the watches of the episodes of a season.

    The media are manual, so their metadata comes from the database.
    """

    def setUp(self):
        """Create a user tracking a manual TV show with two seasons."""
        self.user = get_user_model().objects.create_user(username="test")
        tv_item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.TV.value,
            title="Show",
        )
        self.tv = TV.objects.create(item=tv_item, user=self.user)
        self.season_items = {
            number: Item.objects.create(
                media_id="1",
                source=Sources.MANUAL.value,
                media_type=MediaTypes.SEASON.value,
                season_number=number,
                title="Show",
            )
            for number in (1, 2)
        }
        for number in (1, 2):
            for episode_number in (1, 2, 3):
                Item.objects.create(
                    media_id="1",
                    source=Sources.MANUAL.value,
                    media_type=MediaTypes.EPISODE.value,
                    season_number=number,
                    episode_number=episode_number,
                    title="Show",
                )

    def test_watch_adds_an_episode_to_the_tracked_season(self, _mock_fetch_releases):
        """The watch should be added to the season the user tracks."""
        tracked_season = Season.objects.create(
            item=self.season_items[1],
            user=self.user,
            related_tv=self.tv,
            status=Status.IN_PROGRESS.value,
        )
        end_date = datetime(2025, 1, 2, tzinfo=UTC)

        episode = tracking.watch_episode(
            self.user,
            "1",
            Sources.MANUAL.value,
            1,
            3,
            end_date=end_date,
            notes="Great",
        )

        self.assertEqual(episode, Episode.objects.get(related_season=tracked_season))
        self.assertEqual(episode.item.episode_number, 3)
        self.assertEqual(episode.end_date, end_date)
        self.assertEqual(episode.notes, "Great")

    def test_watch_tracks_a_missing_season_as_in_progress(self, _mock_fetch_releases):
        """An untracked season should be tracked in progress, from its source."""
        episode = tracking.watch_episode(
            self.user,
            "1",
            Sources.MANUAL.value,
            2,
            1,
        )

        season = episode.related_season
        self.assertEqual(season.item, self.season_items[2])
        self.assertEqual(season.related_tv, self.tv)
        self.assertEqual(season.status, Status.IN_PROGRESS.value)
        self.assertEqual(episode.item.episode_number, 1)
        self.assertIsNone(episode.end_date)


class TrackMediaTests(TestCase):
    """Test tracking media from a provider."""

    def setUp(self):
        """Create a user and a manual TV show item."""
        self.user = get_user_model().objects.create_user(username="test")
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.TV.value,
            title="Show",
            image="https://example.com/show.jpg",
        )

    def test_tracks_the_media_with_the_form_fields(self):
        """The media should be saved for the user with the submitted fields."""
        tv = tracking.track_media(
            self.user,
            MediaTypes.TV.value,
            "1",
            Sources.MANUAL.value,
            {"status": Status.PLANNING.value, "score": 8},
        )

        self.assertEqual(tv.item, self.item)
        self.assertEqual(tv.user, self.user)
        self.assertEqual(tv.score, 8)

    def test_raises_the_invalid_form(self):
        """Invalid fields should raise the form with their errors."""
        with self.assertRaises(tracking.InvalidFormError) as context:
            tracking.track_media(
                self.user,
                MediaTypes.TV.value,
                "1",
                Sources.MANUAL.value,
                {"status": Status.PLANNING.value, "score": 11},
            )

        self.assertIn("score", context.exception.form.errors)
        self.assertFalse(TV.objects.exists())

    def test_raises_when_the_tv_show_is_already_tracked(self):
        """A TV show can only be tracked once by each user."""
        TV.objects.create(item=self.item, user=self.user, status=Status.PLANNING.value)

        with self.assertRaises(tracking.AlreadyTrackedError) as context:
            tracking.track_media(
                self.user,
                MediaTypes.TV.value,
                "1",
                Sources.MANUAL.value,
                {"status": Status.PLANNING.value},
            )

        self.assertEqual(context.exception.item, self.item)
        self.assertEqual(TV.objects.count(), 1)


class TrackManualMediaTests(TestCase):
    """Test creating and tracking manual media."""

    def setUp(self):
        """Create a user with a manual TV show and its first season."""
        self.user = get_user_model().objects.create_user(username="test")
        self.tv = TV.objects.create(
            item=Item.objects.create(
                media_id="show",
                source=Sources.MANUAL.value,
                media_type=MediaTypes.TV.value,
                title="Show",
                image="https://example.com/show.jpg",
            ),
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        self.season = Season.objects.create(
            item=Item.objects.create(
                media_id="show",
                source=Sources.MANUAL.value,
                media_type=MediaTypes.SEASON.value,
                season_number=1,
                title="Show",
                image="https://example.com/show.jpg",
            ),
            user=self.user,
            related_tv=self.tv,
            status=Status.IN_PROGRESS.value,
        )

    def test_creates_the_item_and_the_media(self):
        """A standalone media should get a new manual item."""
        movie = tracking.track_manual_media(
            self.user,
            {
                "media_type": MediaTypes.MOVIE.value,
                "title": "Movie",
                "status": Status.COMPLETED.value,
                "score": 7,
            },
        )

        self.assertEqual(movie.item.title, "Movie")
        self.assertEqual(movie.item.source, Sources.MANUAL.value)
        self.assertEqual(movie.user, self.user)
        self.assertEqual(movie.score, 7)

    def test_adds_a_season_to_its_tv_show(self):
        """A season should share the media id of its TV show and belong to it."""
        season = tracking.track_manual_media(
            self.user,
            {
                "media_type": MediaTypes.SEASON.value,
                "parent_tv": self.tv.id,
                "season_number": 2,
                "status": Status.PLANNING.value,
            },
        )

        self.assertEqual(season.related_tv, self.tv)
        self.assertEqual(season.item.media_id, "show")
        self.assertEqual(season.item.season_number, 2)

    def test_adds_an_episode_to_its_season(self):
        """An episode should belong to its season, and through it to the user."""
        episode = tracking.track_manual_media(
            self.user,
            {
                "media_type": MediaTypes.EPISODE.value,
                "parent_season": self.season.id,
                "episode_number": 3,
            },
        )

        self.assertEqual(episode.related_season, self.season)
        self.assertEqual(episode.item.season_number, 1)
        self.assertEqual(episode.item.episode_number, 3)

    def test_rolls_back_the_item_when_the_media_is_invalid(self):
        """The new item shouldn't stay if the media fields don't validate."""
        items_before = Item.objects.count()

        with self.assertRaises(tracking.InvalidFormError) as context:
            tracking.track_manual_media(
                self.user,
                {
                    "media_type": MediaTypes.MOVIE.value,
                    "title": "Movie",
                    "status": Status.COMPLETED.value,
                    "score": 11,
                },
            )

        self.assertIn("score", context.exception.form.errors)
        self.assertEqual(Item.objects.count(), items_before)

    def test_raises_for_a_season_the_tv_show_already_has(self):
        """A duplicate season should raise with the submitted title and number."""
        with self.assertRaises(tracking.DuplicateItemError) as context:
            tracking.track_manual_media(
                self.user,
                {
                    "media_type": MediaTypes.SEASON.value,
                    "parent_tv": self.tv.id,
                    "season_number": 1,
                    "status": Status.PLANNING.value,
                },
            )

        self.assertEqual(context.exception.item.title, "Show")
        self.assertEqual(context.exception.item.season_number, 1)
        self.assertEqual(Season.objects.count(), 1)
