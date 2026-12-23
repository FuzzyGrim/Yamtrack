from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import TV, Item, MediaTypes, Season, Sources, Status


class ShowCommentaryTests(TestCase):
    """Season takes show only when switched on, within the range asked for."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(self.user)

        def item(media_type, season=None):
            return Item.objects.create(
                media_id="1",
                source=Sources.MANUAL.value,
                media_type=media_type,
                title="Show",
                image="http://example.com/s.jpg",
                season_number=season,
            )

        with mock.patch("events.tasks.reload_calendar.delay"):
            self.tv = TV.objects.create(
                user=self.user,
                item=item(MediaTypes.TV.value),
                status=Status.PLANNING.value,
            )
            for number in (1, 2):
                Season.objects.create(
                    user=self.user,
                    item=item(MediaTypes.SEASON.value, number),
                    related_tv=self.tv,
                    status=Status.PLANNING.value,
                    notes=f"take {number}",
                )
        self.url = reverse("show_commentary", args=[self.tv.id])

    def test_off_then_ranged(self):
        """Off then ranged."""
        self.assertNotContains(self.client.get(self.url), "take 1")

        response = self.client.post(self.url, {"mode": "season", "to": "1"})

        self.assertContains(response, "take 1")
        self.assertNotContains(response, "take 2")

    def test_someone_elses_show_is_404(self):
        """Someone elses show is 404."""
        self.client.force_login(
            get_user_model().objects.create_user(
                username="v",
                password="p",  # noqa: S106
            )
        )

        self.assertEqual(self.client.get(self.url).status_code, 404)
