"""Statistics: how many episodes you rated and the best ones."""

from datetime import UTC, datetime
from unittest import mock

from django.test import TestCase

from app import statistics
from app.models import Item, MediaTypes, Season, Sources, Status
from users.models import User


class EpisodeRatingTests(TestCase):
    """The summary counts only rated episodes of your own seasons."""

    def test_summary(self):
        """Two rated episodes give a count, an average and the best first."""
        meta = {
            "max_progress": 3,
            "title": "Show",
            "image": "x",
            "details": {"seasons": 1},
            "episodes": [{"episode_number": n, "image": "x"} for n in (1, 2, 3)],
            "season/1": {"episodes": [1, 2, 3], "image": "x"},
        }
        with mock.patch("app.providers.services.get_media_metadata", return_value=meta):
            user = User.objects.create_user(username="r", password="x")  # noqa: S106
            season = Season.objects.create(
                item=Item.objects.create(
                    media_id="5",
                    source=Sources.TMDB.value,
                    media_type=MediaTypes.SEASON.value,
                    title="Show",
                    image="x",
                    season_number=1,
                ),
                user=user,
                status=Status.IN_PROGRESS.value,
            )
            when = datetime(2026, 1, 1, tzinfo=UTC)
            season.watch(1, when, "", 6)
            season.watch(2, when, "", 9)
            season.watch(3, when, "", None)
        result = statistics.get_episode_ratings(user, None, None)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["average"], 7.5)
        self.assertTrue(result["best"][0]["title"].endswith("S1E2"))
        other = User.objects.create_user(username="o", password="x")  # noqa: S106
        self.assertIsNone(statistics.get_episode_ratings(other, None, None))
