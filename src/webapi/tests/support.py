"""Shared test helpers: fake users, API keys and listens (all values are fake)."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apikeys.models import ApiKey
from listens import entities
from listens.ingest import name_key
from listens.models import Listen
from users.models import User

BASE = "/apis/web/v1/"
PASSWORD = "pw-test-123"  # noqa: S105


def make_user(username):
    """Create a user with the test password."""
    return User.objects.create_user(username=username, password=PASSWORD)


def bearer(user, scopes):
    """Return the request kwargs for a fresh API key with the given scopes."""
    _, plain = ApiKey.issue(user, "test key", scopes=scopes)
    return {"HTTP_AUTHORIZATION": "Bearer " + plain}


def add_listen(
    user, artist="Artist A", track="Track 1", release="Album A", hours_ago=1
):
    """Create a listen hours_ago hours back, with its catalogue rows."""
    row = Listen.objects.create(
        user=user,
        listened_at=timezone.now() - timedelta(hours=hours_ago),
        artist=artist,
        track=track,
        release=release,
        name_key=name_key(artist, track),
    )
    entities.attach(row)
    row.save(update_fields=["song"])
    return row


class WebApiCase(TestCase):
    """Base case with two users, one of them holding a listens:read key."""

    def setUp(self):
        """Create user ana with listens, and user ben with his own listens."""
        self.ana = make_user("ana")
        self.ben = make_user("ben")
        add_listen(self.ana, artist="Ana Artist", track="Ana Song")
        add_listen(self.ben, artist="Ben Artist", track="Ben Song")
        self.read = bearer(self.ana, ["listens:read"])
