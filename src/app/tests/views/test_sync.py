from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from app import sync
from app.models import Item, MediaTypes, Sources


@patch("app.models.Item.fetch_releases")
@patch("app.providers.services.get_media_metadata")
class SyncMetadataViewTests(TestCase):
    """Test the web view that syncs the metadata of an item."""

    def setUp(self):
        """Create a user, log in and create a movie item."""
        credentials = {"username": "test", "password": "12345"}
        get_user_model().objects.create_user(**credentials)
        self.client.login(**credentials)
        self.movie = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Old title",
            image="https://example.com/old.jpg",
        )
        self.cache_key = sync.get_cache_key(MediaTypes.MOVIE.value, "1", "tmdb")
        self.addCleanup(cache.delete, self.cache_key)

    def sync(self, source=Sources.TMDB.value):
        """Post to the sync view from an htmx request."""
        return self.client.post(
            reverse(
                "sync_metadata",
                args=(source, MediaTypes.MOVIE.value, "1"),
            ),
            {"next": "/details"},
            headers={"HX-Request": "true"},
        )

    def test_sync_updates_the_item(self, mock_metadata, _mock_fetch_releases):
        """The item should be updated and a success message shown."""
        mock_metadata.return_value = {
            "title": "New title",
            "image": "https://example.com/new.jpg",
        }

        response = self.sync()

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["HX-Redirect"], "/details")
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "New title")
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(
            messages,
            ["New title was synced to The Movie Database successfully."],
        )

    def test_recent_sync_shows_an_error(self, mock_metadata, _mock_fetch_releases):
        """A sync right after a fetch should show an error and change nothing."""
        cache.set(self.cache_key, {"title": "Cached"}, settings.CACHE_TIMEOUT)

        response = self.sync()

        self.assertEqual(response.status_code, 204)
        mock_metadata.assert_not_called()
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(
            messages,
            ["The data was recently synced, please wait a few seconds."],
        )

    def test_manual_items_cannot_be_synced(self, mock_metadata, _mock_fetch_releases):
        """Manual items should be refused with a 400."""
        response = self.sync(Sources.MANUAL.value)

        self.assertEqual(response.status_code, 400)
        mock_metadata.assert_not_called()
