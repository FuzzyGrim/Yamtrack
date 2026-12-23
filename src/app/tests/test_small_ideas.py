from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from events import alerts
from listens.models import Listen
from users import preferences


class SmallIdeaTests(TestCase):
    """Demo data, goals, low data mode and the weekly digest work."""

    def test_demo_goals_low_data_and_digest(self):
        """Run the demo command, then set goals and ask for a digest."""
        call_command("demo_data", "demo", "pw-demo-1234", stdout=StringIO())
        user = get_user_model().objects.get(username="demo")
        self.assertEqual(Listen.objects.filter(user=user).count(), 30)

        preferences.apply(user, {"low_data": "on", "goal_movie": "5", "goal_x": "1"})
        user.notification_urls = "json://example.invalid/hook"
        user.weekly_digest = True
        user.save()
        self.client.force_login(user)

        page = self.client.get(reverse("journal_overview"))

        self.assertEqual(user.goals, {"movie": 5})
        self.assertContains(page, "data-lowdata")
        self.assertContains(page, "/ 5")
        with mock.patch.object(alerts, "send_user_notification") as send:
            alerts.weekly_digest()
        self.assertIn("Mira Vale", send.call_args.args[3])
