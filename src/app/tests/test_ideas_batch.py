from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apikeys.models import ApiKey
from apikeys.scopes import CALENDAR_SCOPE
from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import Kind, Work
from events import alerts
from ownership.models import Entitlement
from users import preferences


class IdeasBatchTests(TestCase):
    """New list pages, feeds, share target, presets and alerts answer."""

    def setUp(self):
        """Create a user with one rated, completed movie."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
            profile_private=False,
            notification_urls="json://example.invalid/hook",
            evening_checkin=True,
        )
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="http://example.com/h.jpg",
        )

    def movie(self, status, score=None):
        """Track the fixture item."""
        with mock.patch("events.tasks.reload_calendar.delay"):
            return Movie.objects.create(
                user=self.user, item=self.item, status=status, score=score
            )

    def test_pages_open(self):
        """Every new list page answers with the data in it."""
        self.movie(Status.COMPLETED.value, 9)
        self.client.force_login(self.user)

        self.assertContains(self.client.get(reverse("tiers")), "Heat")
        for name in ("pull_list", "rerate", "together", "scan", "nav_settings"):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        shared = self.client.get(reverse("share_target"), {"title": "Heat - IMDb"})
        self.assertIn("q=Heat", shared["Location"])

    def test_visitor_pick(self):
        """A visitor is sent to a well rated title."""
        self.movie(Status.COMPLETED.value, 9)

        response = self.client.get(reverse("public_pick", args=["u"]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(str(self.item.pk), response["Location"])

    def test_stremio_needs_a_feed_key(self):
        """The addon answers only with a calendar scope key."""
        self.assertEqual(
            self.client.get("/feeds/nope/stremio/manifest.json").status_code, 404
        )
        _, raw = ApiKey.issue(self.user, "feed", [CALENDAR_SCOPE])

        response = self.client.get(f"/feeds/{raw}/stremio/manifest.json")

        self.assertEqual(response["Access-Control-Allow-Origin"], "*")

    def test_preset(self):
        """A preset turns libraries on and off."""
        preferences.apply_preset(self.user, "play")

        self.assertTrue(self.user.game_enabled)
        self.assertFalse(self.user.movie_enabled)

    def test_checkin_and_leaving(self):
        """Both alerts fire once when they apply."""
        work = Work.objects.create(kind=Kind.GAME, title="Orbit")
        Entitlement.objects.create(
            user=self.user,
            work=work,
            store="Plus",
            kind=Entitlement.Kind.SUBSCRIPTION,
            leaves_on=timezone.localdate() + timedelta(days=3),
        )
        with mock.patch.object(alerts, "send_user_notification") as send:
            alerts.leaving_soon()
            alerts.leaving_soon()
            alerts.evening_checkin()

        self.assertEqual(send.call_count, 2)
