"""A game you do not track still gets a picture in Playing now."""

from unittest import mock

from django.test import TestCase

from listens import games_live
from users.models import User


class GameCoverTests(TestCase):
    """The cover falls back to SteamGridDB by title."""

    def test_untracked_game_uses_the_grid(self):
        """No tracked game of that name: the picture comes from the grid lookup."""
        user = User.objects.create_user(username="g", password="x")  # noqa: S106
        with mock.patch("catalog.art.grid_url", return_value="http://x/g.png") as grid:
            self.assertEqual(games_live._cover(user, "Mass Effect 1"), "http://x/g.png")
        grid.assert_called_once_with("Mass Effect 1")
