"""Listening, ownership and game routes added after the read API."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apikeys.models import ApiKey
from catalog.models import Kind, Work
from listens.models import Listen, Take


class WriteApiTests(APITestCase):
    """Each route writes for its owner only."""

    def setUp(self):
        """Two users and one game."""
        users = get_user_model().objects
        self.me = users.create_user("w-a")
        self.other = users.create_user("w-b")
        self.game = Work.objects.create(kind=Kind.GAME, title="Celeste")
        self.client.credentials(HTTP_X_API_KEY=self.me.token)

    def test_listen_music_page_and_take(self):
        """A listen makes its song, which can be rated, noted and deleted."""
        body = {"artist": "A", "track": "T", "listened_at": "2026-01-02T03:04:05Z"}
        url = reverse("api_listens")
        first = self.client.post(url, body, format="json")
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(self.client.post(url, body, format="json").status_code, 200)
        listen = Listen.objects.get()
        detail = reverse("api_music_detail", args=["tracks", listen.song_id])
        self.assertEqual(self.client.get(detail).json()["listens"], 1)

        take = self.client.put(
            reverse("api_music_takes"),
            {"kind": "song", "id": listen.song_id, "rating": "4.5"},
            format="json",
        )
        self.assertEqual(take.status_code, 200, take.content)
        self.assertEqual(Take.objects.get().rating, 9)
        day = self.client.get(reverse("api_music_journal", args=["2026-01-02"]))
        self.assertEqual(day.json()["count"], 1)
        year = self.client.get(reverse("api_music_rewind", args=[2026]))
        self.assertEqual(year.json()["total"], 1)

        one = reverse("api_listen_detail", args=[listen.pk])
        _, scrobbler = ApiKey.issue(self.me, "player", ["listens:submit"])
        self.client.credentials(HTTP_X_API_KEY=scrobbler)
        self.assertEqual(self.client.delete(one).status_code, 403)
        self.client.credentials(HTTP_X_API_KEY=self.other.token)
        self.assertEqual(self.client.delete(one).status_code, 404)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.credentials(HTTP_X_API_KEY=self.me.token)
        self.assertEqual(self.client.delete(one).status_code, 204)

    def test_entitlement(self):
        """Add, hide and delete an entitlement."""
        made = self.client.post(
            reverse("api_library_entitlements"),
            {"work_id": self.game.pk, "store": "steam", "kind": "purchase"},
            format="json",
        )
        self.assertEqual(made.status_code, 201, made.content)
        url = reverse("api_library_entitlement", args=[made.json()["id"]])
        hidden = self.client.patch(url, {"hidden": True}, format="json")
        self.assertTrue(hidden.json()["hidden"])
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_game_runs_and_modes(self):
        """A run is stored; a status of another mode is refused."""
        url = reverse("api_work_runs", args=[self.game.pk])
        made = self.client.post(url, {"label": "any%"}, format="json")
        self.assertEqual(made.status_code, 201, made.content)
        self.assertEqual(self.client.get(url).json()["runs"][0]["label"], "any%")
        bad = self.client.put(
            reverse("api_work_modes", args=[self.game.pk]),
            {"kind": "story", "status": "nonsense"},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)
