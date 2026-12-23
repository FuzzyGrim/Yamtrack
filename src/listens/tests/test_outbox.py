from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from listens import ingest, outbox
from listens.models import Outbound

KEYS = {
    "LISTENBRAINZ_TOKEN": "t",
    "LASTFM_API_KEY": "k",
    "LASTFM_SECRET": "s",
    "LASTFM_SESSION_KEY": "sk",
}


def reply(data, *, ok=True):
    """Reply."""
    return mock.Mock(ok=ok, status_code=200, json=mock.Mock(return_value=data))


@override_settings(**KEYS)
class OutboxTests(TestCase):
    """New live plays go out once; old and foreign ones do not."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )

    def play(self, source, ref="1", age=timedelta(minutes=1)):
        """Play."""
        with mock.patch.object(outbox, "_kick"):
            ingest.record(self.user, source, ref, timezone.now() - age, "A", f"T{ref}")
        return sorted(Outbound.objects.values_list("service", flat=True))

    def test_who_gets_what(self):
        """Who gets what."""
        self.assertEqual(self.play("submit:app"), ["lastfm", "listenbrainz"])
        Outbound.objects.all().delete()
        # Navidrome scrobbles Last.fm itself
        self.assertEqual(self.play("navidrome", "2"), ["listenbrainz"])
        Outbound.objects.all().delete()
        self.assertEqual(self.play("koito", "3"), [])
        self.assertEqual(self.play("submit:app", "4", age=timedelta(days=9)), [])

    def test_failure_is_retried_and_ok_is_final(self):
        """Failure is retried and ok is final."""
        self.play("submit:app")

        with mock.patch.object(outbox.requests, "post") as post:
            post.return_value = reply({"error": 16})
            outbox.send()
        self.assertEqual(Outbound.objects.filter(sent_at=None, tries=1).count(), 2)

        Outbound.objects.update(next_try=timezone.now())
        with mock.patch.object(outbox.requests, "post") as post:
            post.side_effect = lambda url, **_kw: reply(
                {"status": "ok"} if "submit" in url else {"scrobbles": {}}
            )
            self.assertEqual(outbox.send(), {"lastfm": 1, "listenbrainz": 1})
            post.reset_mock()
            self.assertEqual(outbox.send(), {})
        post.assert_not_called()

    def test_a_check_page_is_not_success(self):
        """A check page is not success."""
        self.play("submit:app")

        with mock.patch.object(outbox.requests, "post") as post:
            post.return_value = mock.Mock(
                ok=True, json=mock.Mock(side_effect=ValueError)
            )
            outbox.send()

        self.assertFalse(Outbound.objects.exclude(sent_at=None).exists())

    def test_signature_leaves_format_out(self):
        """Signature leaves format out."""
        self.assertEqual(
            outbox.sign({"b": "2", "a": "1", "format": "json"}),
            outbox.sign({"a": "1", "b": "2"}),
        )
