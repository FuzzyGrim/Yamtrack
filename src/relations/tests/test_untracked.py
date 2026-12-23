from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, Movie
from app.providers import services


class UntrackedTitleTests(TestCase):
    """A title gets a library page without a tracking entry."""

    def test_opens_work_page_and_tracks_nothing(self):
        """Opens work page and tracks nothing."""
        self.client.force_login(
            get_user_model().objects.create_user(
                username="u",
                password="p",  # noqa: S106
            )
        )
        data = {"title": "Film", "image": "http://example.com/f.jpg"}
        with mock.patch.object(services, "get_media_metadata", return_value=data):
            response = self.client.post(
                reverse("ml_untracked"),
                {"media_type": "movie", "source": "tmdb", "media_id": "7"},
            )

        work = Item.objects.get(media_id="7").work
        self.assertRedirects(
            response,
            reverse("ml_work", args=[work.id]),
            fetch_redirect_response=False,
        )
        self.assertFalse(Movie.objects.exists())

    def test_rejects_junk(self):
        """Rejects junk."""
        self.client.force_login(
            get_user_model().objects.create_user(
                username="u",
                password="p",  # noqa: S106
            )
        )
        response = self.client.post(reverse("ml_untracked"), {"media_type": "x"})

        self.assertEqual(response.status_code, 400)
