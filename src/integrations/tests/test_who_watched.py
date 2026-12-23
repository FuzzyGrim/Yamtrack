from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Movie
from integrations.models import WatchPrompt
from integrations.webhooks.jellyfin import JellyfinWebhookProcessor

PAYLOAD = {
    "Event": "Stop",
    "Item": {
        "Id": "abc",
        "Type": "Movie",
        "Name": "Perfect Blue",
        "ProviderIds": {"Tmdb": "10494"},
        "UserData": {"Played": True},
    },
}


@patch(
    "app.providers.tmdb.movie",
    return_value={"title": "Perfect Blue", "image": "x", "max_progress": 1},
)
class WhoWatchedTests(TestCase):
    """A finished play can be handed to the profiles that watched it."""

    def setUp(self):
        """Give an owner one household profile and hold plays until answered."""
        users = get_user_model().objects
        self.owner = users.create_user(username="owner", password="p")  # noqa: S106
        self.gran = users.create_user(username="gran", parent=self.owner)
        self.owner.jellyfin_who_watched = "hold"
        self.owner.anime_enabled = False
        self.owner.save(update_fields=["jellyfin_who_watched", "anime_enabled"])
        self.gran.anime_enabled = False
        self.gran.save(update_fields=["anime_enabled"])
        self.client.force_login(self.owner)

    def test_hold_records_nothing_until_picked(self, _movie):
        """The ticked profile gets the play, at the time it happened."""
        JellyfinWebhookProcessor().process_payload(PAYLOAD, self.owner)
        JellyfinWebhookProcessor().process_payload(PAYLOAD, self.owner)
        self.assertFalse(Movie.objects.exists())
        prompt = WatchPrompt.objects.get()
        self.client.post(
            reverse("who_watched"), {"prompt": prompt.pk, "profile": [self.gran.pk]}
        )
        movie = Movie.objects.get()
        self.assertEqual(movie.user, self.gran)
        self.assertEqual(
            movie.end_date, prompt.watched_at.replace(second=0, microsecond=0)
        )
        self.assertFalse(WatchPrompt.objects.exists())

    def test_ask_records_mine_and_asks(self, _movie):
        """In ask mode the owner's play is recorded straight away."""
        self.owner.jellyfin_who_watched = "ask"
        JellyfinWebhookProcessor().process_payload(PAYLOAD, self.owner)
        self.assertEqual(Movie.objects.get().user, self.owner)
        self.assertEqual(WatchPrompt.objects.count(), 1)
        self.assertContains(self.client.get(reverse("who_watched")), "Perfect Blue")

    def test_off_and_strangers(self, _movie):
        """Off asks nothing; another account cannot answer my question."""
        self.owner.jellyfin_who_watched = "off"
        JellyfinWebhookProcessor().process_payload(PAYLOAD, self.owner)
        self.assertFalse(WatchPrompt.objects.exists())
        self.owner.jellyfin_who_watched = "hold"
        Movie.objects.all().delete()
        JellyfinWebhookProcessor().process_payload(PAYLOAD, self.owner)
        prompt = WatchPrompt.objects.get()
        self.client.force_login(self.gran)
        response = self.client.post(reverse("who_watched"), {"prompt": prompt.pk})
        self.assertEqual(response.status_code, 404)
