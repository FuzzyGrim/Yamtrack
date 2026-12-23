from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Work
from ledger.models import Experience, Progress


class CustomTypeTests(TestCase):
    """A name typed in the form becomes a type."""

    def test_add_logs_and_reuses(self):
        """Same title twice is one work; the type name is matched loosely."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(user)
        url = reverse("ml_custom")

        self.client.post(url, {"type": "Theatre", "title": "Hamlet"})
        self.client.post(
            url, {"type": "theatre", "title": "hamlet", "date": "2026-01-02"}
        )

        self.assertEqual(Work.objects.get().facets, ["Theatre"])
        self.assertEqual(Progress.objects.count(), 1)
        self.assertEqual(Experience.objects.count(), 1)
        self.assertContains(self.client.get(url), "Hamlet")
