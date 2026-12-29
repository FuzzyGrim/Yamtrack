from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase

from app import sync
from app.models import Item, MediaTypes, Sources


@patch("app.models.Item.fetch_releases")
@patch("app.providers.services.get_media_metadata")
class SyncMetadataTests(TestCase):
    """Test the metadata sync shared by the web views and the API."""

    def setUp(self):
        """Create a movie, a season and its episode items."""
        self.movie = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Old title",
            image="https://example.com/old.jpg",
        )
        self.episodes = [
            Item.objects.create(
                media_id="2",
                source=Sources.TMDB.value,
                media_type=MediaTypes.EPISODE.value,
                title="Old show title",
                image="https://example.com/old-episode.jpg",
                season_number=1,
                episode_number=number,
            )
            for number in (1, 2)
        ]

    def tearDown(self):
        """Remove the cached metadata seeded by the tests."""
        cache.delete(sync.get_cache_key(MediaTypes.MOVIE.value, "1", "tmdb"))

    def test_updates_the_item(self, mock_metadata, mock_fetch_releases):
        """The item should get the title and image of the provider."""
        mock_metadata.return_value = {
            "title": "New title",
            "image": "https://example.com/new.jpg",
        }

        item = sync.sync_metadata(MediaTypes.MOVIE.value, "1", Sources.TMDB.value)

        self.assertEqual(item, self.movie)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "New title")
        self.assertEqual(self.movie.image, "https://example.com/new.jpg")
        mock_fetch_releases.assert_called_once_with(delay=False)

    @patch("app.providers.tmdb.process_episodes")
    def test_season_updates_its_episode_items(
        self,
        mock_process_episodes,
        mock_metadata,
        _mock_fetch_releases,
    ):
        """Syncing a season should update the episode items that exist."""
        mock_metadata.return_value = {
            "title": "New show title",
            "image": "https://example.com/season.jpg",
        }
        mock_process_episodes.return_value = [
            {"episode_number": 1, "image": "https://example.com/episode-1.jpg"},
            {"episode_number": 3, "image": "https://example.com/episode-3.jpg"},
        ]

        item = sync.sync_metadata(
            MediaTypes.SEASON.value,
            "2",
            Sources.TMDB.value,
            season_number=1,
        )

        self.assertEqual(item.media_type, MediaTypes.SEASON.value)
        self.assertEqual(item.season_number, 1)
        self.episodes[0].refresh_from_db()
        self.assertEqual(self.episodes[0].title, "New show title")
        self.assertEqual(self.episodes[0].image, "https://example.com/episode-1.jpg")
        self.episodes[1].refresh_from_db()
        self.assertEqual(self.episodes[1].title, "Old show title")
        self.assertFalse(Item.objects.filter(episode_number=3).exists())

    def test_manual_items_cannot_be_synced(self, mock_metadata, _mock_fetch_releases):
        """Manual items should raise ManualSyncError."""
        with self.assertRaises(sync.ManualSyncError):
            sync.sync_metadata(MediaTypes.MOVIE.value, "1", Sources.MANUAL.value)
        mock_metadata.assert_not_called()

    def test_recently_fetched_metadata_cannot_be_synced(
        self,
        mock_metadata,
        _mock_fetch_releases,
    ):
        """A sync right after a fetch should say how many seconds to wait."""
        cache_key = sync.get_cache_key(MediaTypes.MOVIE.value, "1", "tmdb")
        # The providers cache the metadata with the default timeout, which is
        # CACHE_TIMEOUT outside of the tests
        cache.set(cache_key, {"title": "Cached"}, settings.CACHE_TIMEOUT)

        with self.assertRaises(sync.RecentlySyncedError) as context:
            sync.sync_metadata(MediaTypes.MOVIE.value, "1", Sources.TMDB.value)

        self.assertIn(context.exception.retry_after, range(1, sync.SYNC_COOLDOWN + 1))
        mock_metadata.assert_not_called()

    def test_older_cached_metadata_is_fetched_again(
        self,
        mock_metadata,
        _mock_fetch_releases,
    ):
        """Metadata cached before the cooldown should be deleted and fetched."""
        cache_key = sync.get_cache_key(MediaTypes.MOVIE.value, "1", "tmdb")
        cache.set(cache_key, {"title": "Cached"}, settings.CACHE_TIMEOUT - 60)
        mock_metadata.return_value = {
            "title": "New title",
            "image": "https://example.com/new.jpg",
        }

        sync.sync_metadata(MediaTypes.MOVIE.value, "1", Sources.TMDB.value)

        self.assertIsNone(cache.get(cache_key))
        mock_metadata.assert_called_once()
