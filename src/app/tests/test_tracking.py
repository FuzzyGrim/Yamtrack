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

        season = tracking.watch_episode(
            self.user,
            "1",
            Sources.MANUAL.value,
            1,
            3,
            end_date=end_date,
            notes="Great",
        )

        self.assertEqual(season, tracked_season)
        episode = Episode.objects.get(related_season=season)
        self.assertEqual(episode.item.episode_number, 3)
        self.assertEqual(episode.end_date, end_date)
        self.assertEqual(episode.notes, "Great")

    def test_watch_tracks_a_missing_season_as_in_progress(self, _mock_fetch_releases):
        """An untracked season should be tracked in progress, from its source."""
        season = tracking.watch_episode(
            self.user,
            "1",
            Sources.MANUAL.value,
            2,
            1,
        )

        self.assertEqual(season.item, self.season_items[2])
        self.assertEqual(season.related_tv, self.tv)
        self.assertEqual(season.status, Status.IN_PROGRESS.value)
        episode = Episode.objects.get(related_season=season)
        self.assertEqual(episode.item.episode_number, 1)
        self.assertIsNone(episode.end_date)
