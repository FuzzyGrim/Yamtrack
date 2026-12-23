"""The preferences list and the time unit preference."""

from django.test import TestCase
from django.urls import reverse

from app import formatters
from app.templatetags.app_tags import hours_for
from users.models import DateFormatChoices, User


class TimeUnitTests(TestCase):
    """Lengths of time follow the chosen unit; bad values are ignored."""

    def setUp(self):
        """Sign a user in."""
        self.user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        self.client.force_login(self.user)

    def test_formats(self):
        """Each unit renders the same minutes its own way."""
        self.assertEqual(formatters.duration(1550), "25h 50min")
        self.assertEqual(formatters.duration(1550, "h"), "25.8 h")
        self.assertEqual(formatters.duration(1550, "d"), "1d 1h 50min")
        self.assertEqual(hours_for(2.5, self.user), "2.5 hours")
        self.user.time_unit = "hm"
        self.assertEqual(hours_for(2.5, self.user), "2h 30min")

    def test_saving_validates(self):
        """A known unit is saved; an unknown date format changes nothing."""
        self.client.post(
            reverse("preferences"), {"time_unit": "d", "date_format": "nope"}
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.time_unit, "d")
        self.assertEqual(self.user.date_format, DateFormatChoices.ISO)
