from datetime import UTC, datetime
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from app import details
from app.models import TV, Episode, Item, MediaTypes, Season, Sources, Status


@patch("app.models.Item.fetch_releases")
class DetailsTests(TestCase):
    """Test the user's tracking data of the detail pages.

    The media are manual, so their metadata comes from the database.
    """

    def setUp(self):
        """Create a user tracking a season without an image, with two episodes."""
        self.user = get_user_model().objects.create_user(username="test")
        tv = TV.objects.create(
            item=Item.objects.create(
                media_id="1",
                source=Sources.MANUAL.value,
                media_type=MediaTypes.TV.value,
                title="Show",
            ),
            user=self.user,
        )
        self.season = Season.objects.create(
            item=Item.objects.create(
                media_id="1",
                source=Sources.MANUAL.value,
                media_type=MediaTypes.SEASON.value,
                season_number=1,
                title="Show",
                image=settings.IMG_NONE,
            ),
            user=self.user,
            related_tv=tv,
            status=Status.IN_PROGRESS.value,
        )
        self.episode_items = {
            number: Item.objects.create(
                media_id="1",
                source=Sources.MANUAL.value,
                media_type=MediaTypes.EPISODE.value,
                season_number=1,
                episode_number=number,
                title="Show",
            )
            for number in (1, 2)
        }

    def _watch(self, episode_number, day):
        """Add a watch of an episode of the season on a day of January."""
        return Episode.objects.create(
            item=self.episode_items[episode_number],
            related_season=self.season,
            end_date=datetime(2025, 1, day, tzinfo=UTC),
        )

    def test_get_user_medias_fills_a_missing_image(self, _mock_fetch_releases):
        """The item should get the image of the metadata when it has none."""
        user_medias = details.get_user_medias(
            self.user,
            {"image": "https://example.com/season.jpg"},
            MediaTypes.SEASON.value,
            "1",
            Sources.MANUAL.value,
            season_number=1,
        )

        self.assertEqual(list(user_medias), [self.season])
        self.season.item.refresh_from_db()
        self.assertEqual(self.season.item.image, "https://example.com/season.jpg")

    def test_get_tracked_episodes_from_the_latest_watch(self, _mock_fetch_releases):
        """The watches should be grouped by episode, the latest first."""
        first_watch = self._watch(1, 1)
        rewatch = self._watch(1, 20)
        second_episode = self._watch(2, 2)

        tracked = details.get_tracked_episodes(
            self.user,
            "1",
            Sources.MANUAL.value,
            1,
        )

        self.assertEqual(tracked, {1: [rewatch, first_watch], 2: [second_episode]})

    def test_get_tracked_episodes_of_some_episodes(self, _mock_fetch_releases):
        """Only the asked episode numbers should be returned."""
        self._watch(1, 1)
        second_episode = self._watch(2, 2)

        tracked = details.get_tracked_episodes(
            self.user,
            "1",
            Sources.MANUAL.value,
            1,
            [2],
        )

        self.assertEqual(tracked, {2: [second_episode]})
