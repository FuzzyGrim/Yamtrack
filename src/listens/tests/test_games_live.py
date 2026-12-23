"""The open game source endpoint and Playing now."""

import json

from django.test import TestCase
from django.urls import reverse

from listens import live
from users.models import User


class GameSourceTests(TestCase):
    """A pushed game shows in Playing now and can be cleared."""

    def setUp(self):
        """Create a user with an API token."""
        self.user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        self.user.token = "tok123"  # noqa: S105
        self.user.save()

    def push(self, body, token="tok123"):  # noqa: S107
        """POST a game update."""
        return self.client.post(
            reverse("ml_games_playing"),
            json.dumps(body),
            content_type="application/json",
            headers={"Authorization": f"Token {token}"},
        )

    def test_game_appears_and_clears(self):
        """A pushed game is listed, then removed when stopped."""
        self.assertEqual(
            self.push({"title": "Warframe", "source": "pc"}).status_code, 200
        )
        shown = live.items(self.user)
        self.assertEqual([i["title"] for i in shown], ["Warframe"])
        self.assertEqual(shown[0]["kind"], "game")
        self.push({"stopped": True, "source": "pc"})
        self.assertEqual(live.items(self.user), [])

    def test_bad_token_and_body(self):
        """No token is 401, no title is 400."""
        bad = self.push({"title": "x"}, token="nope")  # noqa: S106
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(self.push({"nothing": 1}).status_code, 400)
