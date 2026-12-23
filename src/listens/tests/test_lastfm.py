from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from apikeys.models import ApiKey
from listens.models import Listen, NowPlaying

STAMP = int(datetime(2026, 1, 2, 12, tzinfo=UTC).timestamp())


class LastfmApiTests(TestCase):
    """Last.fm-compatible submissions with scoped keys."""

    def setUp(self):
        """Create a user with a submit key and a read-only key."""
        self.user = get_user_model().objects.create_user("l", password="p")  # noqa: S106
        self.key = ApiKey.issue(self.user, "s", ["listens:submit"])[1]
        self.read = ApiKey.issue(self.user, "r", ["listens:read"])[1]
        self.client = Client(enforce_csrf_checks=True)

    def call(self, **data):
        """POST one API call."""
        return self.client.post("/2.0/", {"format": "json", **data})

    def test_mobile_session(self):
        """The API key as password becomes the session key."""
        ok = self.call(method="auth.getMobileSession", username="L", password=self.key)
        self.assertEqual(ok.json()["session"]["key"], self.key)
        for password in ("p", self.read):
            bad = self.call(
                method="auth.getMobileSession", username="l", password=password
            )
            self.assertEqual(bad.json()["error"], 4)

    def test_scrobble_batch(self):
        """Good tracks are stored once, bad ones are ignored."""
        data = {
            "method": "track.scrobble",
            "sk": self.key,
            "artist[0]": "Yoko Kanno",
            "track[0]": "Tank!",
            "timestamp[0]": str(STAMP),
            "duration[0]": "200",
            "artist[1]": "",
            "track[1]": "x",
            "timestamp[1]": "junk",
        }
        for _ in range(2):
            reply = self.call(**data).json()
        self.assertEqual(reply["scrobbles"]["@attr"], {"accepted": 1, "ignored": 1})
        self.assertEqual(Listen.objects.get().track_ms, 200000)

    def test_now_playing_xml(self):
        """Without format=json the reply is XML."""
        reply = self.client.post(
            "/2.0/",
            {
                "method": "track.updateNowPlaying",
                "sk": self.key,
                "artist": "A & B",
                "track": "T",
            },
        )
        self.assertContains(reply, "<artist>A &amp; B</artist>")
        self.assertEqual(NowPlaying.objects.get().track, "T")

    def test_needs_submit_scope(self):
        """A read key or no key cannot scrobble."""
        for key in (self.read, "", "nope"):
            reply = self.call(method="track.scrobble", sk=key)
            self.assertEqual(reply.status_code, 403)
        self.assertFalse(Listen.objects.exists())
