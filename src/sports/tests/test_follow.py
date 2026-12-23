"""Follows, fixtures, spoilers, the classic shelf and the calendar feed."""

from datetime import UTC, datetime

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apikeys.models import ApiKey
from apikeys.scopes import CALENDAR_SCOPE
from sports import fixtures, services
from sports.models import Event, Follow

WHEN = datetime(2026, 12, 20, 19, 30, tzinfo=UTC)
ROW = {
    "idEvent": "7",
    "strEvent": "Reds vs Blues",
    "strHomeTeam": "Reds FC",
    "strAwayTeam": "Blues",
    "idHomeTeam": "133",
    "strLeague": "Cup",
    "strTimestamp": "2026-12-20T19:30:00",
}


class FollowTests(TestCase):
    """What a follower sees."""

    def setUp(self):
        """One logged in user."""
        self.user = get_user_model().objects.create_user("f", password="x")  # noqa: S106
        self.client.force_login(self.user)

    def test_sync_updates_the_result_once(self):
        """A second pull updates the same event under the followed name."""
        Follow.objects.create(
            user=self.user, kind="team", name="Reds", sportsdb_id="133"
        )
        fixtures.sync(lambda *_: [ROW])
        fixtures.sync(lambda *_: [{**ROW, "intHomeScore": "2", "intAwayScore": "0"}])
        event = Event.objects.get()
        self.assertEqual(event.result, "2-0")
        self.assertEqual(event.participants, ["Reds", "Blues"])
        self.assertEqual(services.followed_events(self.user), [event])

    def test_dead_source_is_skipped(self):
        """A failing source raises nothing."""
        Follow.objects.create(
            user=self.user, kind="competition", name="Cup", sportsdb_id="1"
        )

        def boom(*_):
            raise requests.Timeout

        with self.assertLogs("sports.fixtures", "WARNING"):
            self.assertEqual(fixtures.sync(boom), 0)

    def test_follow_pages_and_feed(self):
        """Follow, see the feed, unfollow; a bad token gets nothing."""
        services.add_event(title="Final", starts_at=WHEN, competition="Cup")
        services.add_event(title="Other", starts_at=WHEN, competition="League")
        self.client.post(
            reverse("ml_follow_add"), {"kind": "competition", "name": "cup"}
        )
        self.assertContains(self.client.get(reverse("ml_events")), "Unfollow")
        self.client.logout()
        old = self.client.get(reverse("ml_events_ics", args=[self.user.token]))
        self.assertEqual(old.status_code, 401)
        _, key = ApiKey.issue(self.user, "cal", [CALENDAR_SCOPE])
        feed = self.client.get(reverse("ml_events_ics", args=[key]))
        self.assertContains(feed, "SUMMARY:Final")
        self.assertNotContains(feed, "Other")
        bad = self.client.get(reverse("ml_events_ics", args=["nope"]))
        self.assertEqual(bad.status_code, 401)
        self.client.force_login(self.user)
        follow = Follow.objects.get()
        self.client.post(reverse("ml_follow_remove", args=[follow.id]))
        self.assertFalse(Follow.objects.exists())

    def test_spoiler_classic_and_moments(self):
        """The score is folded until watched; classics have their own shelf."""
        event = services.add_event(title="Final", starts_at=WHEN, result="3-1")
        services.add_event(title="Dull", starts_at=WHEN)
        url = reverse("ml_event", args=[event.id])
        self.assertContains(self.client.get(url), "spoiler")
        self.client.post(
            reverse("ml_event_attend", args=[event.id]),
            {"status": "watched", "classic": "on", "moments": "88:00 winner"},
        )
        page = self.client.get(url)
        self.assertNotContains(page, "spoiler")
        self.assertContains(page, "88:00 winner")
        shelf = self.client.get(reverse("ml_events") + "?classic=1")
        self.assertContains(shelf, "Final")
        self.assertNotContains(shelf, "Dull")
