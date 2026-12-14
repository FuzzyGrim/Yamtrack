"""Events and attendance."""

from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from sports import services
from sports.models import Attendance, Event

WHEN = datetime(2026, 12, 20, 19, 30, tzinfo=UTC)


class SportsTests(TestCase):
    """Idempotent events, validated attendance, working pages."""

    def setUp(self):
        """One user."""
        self.user = get_user_model().objects.create_user("s", password="x")  # noqa: S106

    def test_source_ref_is_idempotent(self):
        """The same source id returns the same event."""
        one = services.add_event(
            title="A v B", starts_at=WHEN, source="x", source_ref="1"
        )
        two = services.add_event(
            title="changed", starts_at=WHEN, source="x", source_ref="1"
        )
        self.assertEqual(one.id, two.id)
        self.assertEqual(Event.objects.count(), 1)

    def test_attend_validates(self):
        """Bad status and bad ratings are refused; good ones update in place."""
        event = services.add_event(title="Race", starts_at=WHEN, type="race")
        with self.assertRaises(ValueError):
            services.attend(self.user, event, "nope")
        with self.assertRaises(ValueError):
            services.attend(self.user, event, "attended", "5.7")
        services.attend(self.user, event, "planned")
        row = services.attend(self.user, event, "attended", "4.5", "great")
        self.assertEqual(Attendance.objects.count(), 1)
        self.assertEqual(str(row.rating), "4.5")

    def test_pages(self):
        """Add through the form, then attend through the page."""
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("ml_event_add"),
            {
                "title": "Final",
                "starts_at": "2026-12-20 19:30",
                "participants": "A, B",
                "result": "2-1",
            },
        )
        event = Event.objects.get()
        self.assertRedirects(resp, reverse("ml_event", args=[event.id]))
        self.assertEqual(event.participants, ["A", "B"])
        self.client.post(
            reverse("ml_event_attend", args=[event.id]), {"status": "watched"}
        )
        self.assertEqual(Attendance.objects.get().status, "watched")
        self.assertContains(self.client.get(reverse("ml_events")), "Final")

    def test_bad_form_adds_nothing(self):
        """A missing start time adds nothing."""
        self.client.force_login(self.user)
        self.client.post(reverse("ml_event_add"), {"title": "x"})
        self.assertEqual(Event.objects.count(), 0)
