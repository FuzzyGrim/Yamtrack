from unittest import mock

from django.test import SimpleTestCase

from gameplay import achievements


class SteamRarityTests(SimpleTestCase):
    """Global unlock shares come from Steam's public endpoint."""

    def test_rarity(self):
        """Percentages may arrive as text; a failure means no rarity."""
        get = mock.Mock()
        get.return_value.json.return_value = {
            "achievementpercentages": {
                "achievements": [{"name": "A", "percent": "12.345"}]
            }
        }
        self.assertEqual(achievements.steam_rarity(1, get), {"A": 12.35})
        get.return_value.json.side_effect = ValueError
        self.assertEqual(achievements.steam_rarity(1, get), {})
