from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from app.models import Game
from integrations.imports import steam
from ownership.models import Entitlement

GAMES = {
    "response": {
        "games": [
            {"appid": 730, "name": "A", "playtime_forever": 1250, "playtime_2weeks": 5},
            {"appid": 570, "name": "B", "playtime_forever": 0, "playtime_2weeks": 0},
            {"appid": 440, "name": "C", "playtime_forever": 500, "playtime_2weeks": 0},
        ],
    },
}


@override_settings(ML_STEAM_OWNERSHIP=True)
class SteamOwnershipTests(TestCase):
    """Steam import writes ownership and never floods Planning."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106

    def _run(self):
        with (
            patch(
                "integrations.imports.steam.services.api_request",
                return_value=GAMES,
            ),
            patch(
                "integrations.imports.steam.external_game",
                side_effect=[1, 2, 3],
            ),
            patch(
                "integrations.imports.steam.services.get_media_metadata",
                side_effect=[
                    {"title": t, "image": "http://x/i.jpg"} for t in ("A", "B", "C")
                ],
            ),
        ):
            return steam.importer("7656", self.user, "new")

    def test_owned_games_become_entitlements_not_planning(self):
        """All 3 games are owned and listed; the unplayed one is Owned, not Planning."""
        self._run()
        self.assertEqual(Entitlement.objects.filter(user=self.user).count(), 3)
        self.assertEqual(Game.objects.filter(user=self.user).count(), 3)
        self.assertEqual(Game.objects.filter(status="Owned").count(), 1)
        self.assertFalse(Game.objects.filter(status="Planning").exists())

    def test_reimport_adds_nothing(self):
        """A second import adds no entitlements and no games."""
        self._run()
        with (
            patch(
                "integrations.imports.steam.services.api_request",
                return_value=GAMES,
            ),
            patch(
                "integrations.imports.steam.external_game",
                side_effect=[1, 2, 3],
            ),
            patch(
                "integrations.imports.steam.services.get_media_metadata",
                side_effect=[
                    {"title": t, "image": "http://x/i.jpg"} for t in ("A", "B", "C")
                ],
            ),
        ):
            steam.importer("7656", self.user, "new")
        self.assertEqual(Entitlement.objects.count(), 3)
        self.assertEqual(Game.objects.count(), 3)
