from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Kind, Work
from ledger.models import Experience


class MonthRewindTests(TestCase):
    """A month narrows the year and can be saved as a picture."""

    def test_month_image(self):
        """This month has the entry, another month is empty."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(user)
        work = Work.objects.create(kind=Kind.choices[0][0], title="Heat")
        now = timezone.localtime()
        Experience.objects.create(user=user, work=work, ended_at=now)
        url = reverse("ml_rewind_year", args=[now.year])

        image = self.client.get(url, {"month": now.month, "image": ""})
        other = self.client.get(url, {"month": now.month % 12 + 1})

        self.assertEqual(image["Content-Type"], "image/svg+xml")
        self.assertContains(image, "Heat")
        self.assertContains(other, "Nothing logged")
