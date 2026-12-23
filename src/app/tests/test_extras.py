from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Sources, Status
from listens import live


class ExtrasTests(TestCase):
    """The small pages open, and public feeds respect a private profile."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_superuser(
            username="u",
            password="p",  # noqa: S106
        )
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Film <x>",
            image="http://example.com/f.jpg",
        )
        with mock.patch("events.tasks.reload_calendar.delay"):
            Movie.objects.create(
                user=self.user, item=item, status=Status.IN_PROGRESS.value
            )

    def test_own_pages_open(self):
        """Own pages open."""
        self.client.force_login(self.user)
        for name in ("on_this_day", "unplayed", "data_health", "instance_health"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("random_pick")).status_code, 302)

    def test_public_feeds_follow_the_profile(self):
        """Public feeds follow the profile."""
        urls = [
            reverse("media_feed", args=["u", "movie"]),
            reverse("now_json", args=["u"]),
            reverse("currently_svg", args=["u"]),
        ]
        with mock.patch.object(live, "items", return_value=[]):
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 404, url)
            self.user.profile_private = False
            self.user.save()
            for url in urls:
                response = self.client.get(url)
                self.assertContains(response, "Film")
                if url.endswith("svg"):
                    self.assertContains(response, "Film &lt;x&gt;")

    def test_arr_list_needs_the_feed_key(self):
        """Arr list needs the feed key."""
        url = reverse("arr_list", args=["nope", "radarr"])

        self.assertEqual(self.client.get(url).status_code, 404)
