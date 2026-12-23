from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Movie, Sources, Status
from app.providers import services


class WatchedTodayTests(TestCase):
    """One tap files a film once."""

    def test_twice_makes_one_entry(self):
        """The second tap changes nothing."""
        self.client.force_login(
            get_user_model().objects.create_user(
                username="u",
                password="p",  # noqa: S106
            )
        )
        data = {
            "title": "Heat",
            "image": "http://example.com/h.jpg",
            "max_progress": 1,
        }
        post = {"source": Sources.TMDB.value, "media_id": "949"}
        with (
            mock.patch.object(services, "get_media_metadata", return_value=data),
            mock.patch("events.tasks.reload_calendar.delay"),
        ):
            self.client.post(reverse("watched_today"), post)
            self.client.post(reverse("watched_today"), post)

        self.assertEqual(
            list(Movie.objects.values_list("status", flat=True)),
            [Status.COMPLETED.value],
        )
