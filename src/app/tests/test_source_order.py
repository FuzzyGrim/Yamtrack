from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import config
from app.models import MediaTypes, Sources
from app.providers import services

EMPTY = {"page": 1, "total_results": 0, "total_pages": 1, "results": []}


class SourceOrderTests(TestCase):
    """Search falls back down the user's source order."""

    def setUp(self):
        """Create a user who tries MangaUpdates, then AniList."""
        self.user = get_user_model().objects.create_user("o", password="p")  # noqa: S106
        self.user.default_sources = {
            "manga": Sources.MANGAUPDATES.value,
            "manga_then": Sources.ANILIST.value,
        }
        self.user.save()
        self.client.force_login(self.user)

    def test_order(self):
        """The two choices come first, the rest follow."""
        order = config.get_source_order(
            MediaTypes.MANGA.value, self.user.default_sources
        )
        self.assertEqual(order, [Sources.MANGAUPDATES, Sources.ANILIST, Sources.MAL])

    @patch("app.providers.services.search")
    def test_falls_back_on_error_and_empty(self, search):
        """A failing source and an empty one are both passed over."""
        search.side_effect = [
            services.ProviderAPIError(Sources.MANGAUPDATES.value, OSError("down")),
            EMPTY,
            EMPTY,
        ]
        response = self.client.get(reverse("search") + "?media_type=manga&q=x")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [c.args[3] for c in search.call_args_list],
            ["mangaupdates", "anilist", "mal"],
        )
        self.assertEqual(response.context["source"], "anilist")
