from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Game, Item


class SearchTrackedGameTests(TestCase):
    """Search must render tracked and untracked results."""

    def test_untracked_result(self):
        """A result with no entry used to crash the card."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(user)
        result = {
            "media_id": "8",
            "source": "igdb",
            "media_type": "game",
            "title": "New",
            "image": "x",
        }
        found = {"page": 1, "total_pages": 1, "total_results": 1, "results": [result]}

        with mock.patch("app.providers.services.search", return_value=found):
            response = self.client.get(
                reverse("search"), {"media_type": "game", "q": "n"}
            )

        self.assertContains(response, "New")

    def test_tracked_game_result(self):
        """The hide button used the result's missing id and crashed the page."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(user)
        item = Item.objects.create(
            media_id="7", source="igdb", media_type="game", title="G", image="x"
        )
        Game.objects.bulk_create([Game(user=user, item=item, status="Completed")])
        result = {
            "media_id": "7",
            "source": "igdb",
            "media_type": "game",
            "title": "G",
            "image": "x",
        }
        found = {"page": 1, "total_pages": 1, "total_results": 1, "results": [result]}

        with mock.patch("app.providers.services.search", return_value=found):
            response = self.client.get(
                reverse("search"), {"media_type": "game", "q": "g"}
            )

        self.assertContains(response, f"/game-data/{item.id}/hide")
