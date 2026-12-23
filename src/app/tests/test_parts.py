from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import breakdown
from app.models import Anime, AnimeEpisode, AnimeLink, Item, MediaTypes, Status


class PartRatingTests(TestCase):
    """Grouped season and episode ratings, and the franchise box."""

    def setUp(self):
        """One user with a show and two linked seasons."""
        self.user = get_user_model().objects.create_user(username="parts")
        self.client.force_login(self.user)
        self.items = [
            Item.objects.create(
                media_id=str(n),
                source="mal",
                media_type=MediaTypes.ANIME.value,
                title=f"Part {n}",
                image="https://example.com/a.jpg",
            )
            for n in (1, 2, 3)
        ]
        self.rows = [
            Anime(item=item, user=self.user, status=Status.COMPLETED.value, score=score)
            for item, score in zip(self.items, (9, 9, 4), strict=True)
        ]
        Anime.objects.bulk_create(self.rows)
        for number, child in enumerate(self.items[1:], start=2):
            AnimeLink.objects.create(
                user=self.user, parent=self.items[0], child=child, number=number
            )

    def test_equal_neighbours_join(self):
        """Ranges stop at a change of score or a gap."""
        self.assertEqual(
            breakdown.ranges({1: 9, 2: 9, 3: 4, 5: 4}, "S"),
            [("S1-S2", 9), ("S3", 4), ("S5", 4)],
        )

    def test_seasons_show_only_when_switched_on(self):
        """The toggle decides; the first entry counts as season one."""
        first = Anime.objects.get(item=self.items[0])
        self.assertEqual(breakdown.parts(first), [])
        first.show_parts = True
        self.assertEqual(breakdown.parts(first), [("S1-S2", 9), ("S3", 4)])

    @mock.patch("app.anime_episodes.services.get_media_metadata")
    @mock.patch("app.anime_episodes.fetch", return_value={})
    def test_episode_rating_saves_and_clears(self, _fetch, metadata):
        """An episode keeps a score and comment until both are emptied."""
        metadata.return_value = {"max_progress": 3}
        url = reverse("anime_episode_save", args=[self.items[0].id])
        response = self.client.post(url, {"number": "2", "score": "8", "notes": "good"})
        self.assertContains(response, "good")
        self.assertEqual(AnimeEpisode.objects.get().score, 8)
        self.client.post(url, {"number": "2", "score": "", "notes": ""})
        self.assertFalse(AnimeEpisode.objects.exists())

    def test_family_box_lists_seasons_from_a_child(self):
        """A later season shows every season, the first included, without a scroll."""
        response = self.client.get(reverse("anime_panel", args=[self.items[2].id]))
        self.assertEqual(
            [link.child.title for link in response.context["groups"][0][1]],
            ["Part 1", "Part 2", "Part 3"],
        )
        self.assertNotContains(response, "overflow-x-auto")
