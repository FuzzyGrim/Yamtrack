from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import MediaTypes, Sources


class GameSearchTests(TestCase):
    """Game search must render: results have no item id and no target user."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

    @patch("app.providers.services.search")
    def test_game_search_renders(self, mock_search):
        """A game result renders the card instead of a 500."""
        mock_search.return_value = {
            "page": 1,
            "total_results": 1,
            "total_pages": 1,
            "results": [
                {
                    "media_id": "1",
                    "title": "Rebel Galaxy",
                    "media_type": MediaTypes.GAME.value,
                    "source": Sources.IGDB.value,
                    "image": "http://example.com/image.jpg",
                },
            ],
        }
        response = self.client.get(reverse("search") + "?media_type=game&q=rebel")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rebel Galaxy")
