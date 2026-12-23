from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog import credits as credit_rows
from catalog.models import Credit, Kind, Work


class CreditTests(TestCase):
    """Creator pages gather one name across media."""

    def test_one_page_across_media(self):
        """One page across media."""
        self.client.force_login(
            get_user_model().objects.create_user(
                username="u",
                password="p",  # noqa: S106
            )
        )
        film = Work.objects.create(kind=Kind.MOVIE, title="The Film")
        game = Work.objects.create(kind=Kind.GAME, title="The Game")
        credit_rows.record(film, {"director": ["Sam Doe"], "studios": None})
        credit_rows.record(game, {"companies": [{"name": "Sam Doe"}]})
        credit_rows.record(game, {"companies": ["Sam Doe"]})

        self.assertEqual(Credit.objects.count(), 2)
        page = self.client.get(reverse("ml_creator", args=["sam doe"]))
        self.assertContains(page, "The Film")
        self.assertContains(page, "The Game")
        self.assertContains(self.client.get(reverse("ml_creators")), "Sam Doe")
