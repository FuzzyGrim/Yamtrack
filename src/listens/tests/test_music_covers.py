from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from listens.models import Release


class MusicCoverTests(TestCase):
    """Covers in lists, the missing artwork queue and the own-only page."""

    def setUp(self):
        """Create a user with one album that has art and one that has none."""
        self.user = get_user_model().objects.create_user("c", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.bare = Release.objects.create(user=self.user, title="No Art", key="no art")
        Release.objects.create(
            user=self.user, title="Has Art", key="has art", cover_url="https://x/y.jpg"
        )

    def test_missing_art_lists_only_albums_without_a_cover(self):
        """The queue names the bare album and leaves out the one with art."""
        url = reverse("ml_missing_art", args=[self.user.username])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        titles = [r.title for r in response.context["releases"]]
        self.assertEqual(titles, ["No Art"])

    def test_music_page_shows_the_missing_art_count(self):
        """The overview links to the queue with its count."""
        url = reverse("ml_music", args=[self.user.username])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["missing_art"], 1)
        self.assertEqual(self.bare.cover_url, "")
