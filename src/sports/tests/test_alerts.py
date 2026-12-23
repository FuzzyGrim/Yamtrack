"""Fixture alerts."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from sports import services
from sports.models import Follow


class AlertTests(TestCase):
    """Only the next day's followed fixtures, without results."""

    def test_alerts(self):
        """One message, no score, nothing for later or unfollowed events."""
        user = get_user_model().objects.create_user("s", notification_urls="json://x")
        Follow.objects.create(user=user, kind="competition", name="Cup")
        now = timezone.now()
        for title, hours, comp in (
            ("Soon", 3, "Cup"),
            ("Later", 48, "Cup"),
            ("Other", 3, "League"),
        ):
            services.add_event(
                title=title,
                competition=comp,
                starts_at=now + timedelta(hours=hours),
                result="2-1",
            )
        with patch.object(services, "send_user_notification") as send:
            self.assertEqual(services.send_fixture_alerts([user], now), 1)
        body = send.call_args[0][3]
        self.assertIn("Soon", body)
        for absent in ("Later", "Other", "2-1"):
            self.assertNotIn(absent, body)
