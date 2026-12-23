"""ListenBrainz relay and sync."""

import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from listens import relay
from listens.models import Listen

ITEM = {
    "listened_at": 1796000000,
    "track_metadata": {"artist_name": "Slowdive", "track_name": "Sugar for the Pill"},
}


class RelayTests(TestCase):
    """Submissions are forwarded; history is pulled in pages."""

    def setUp(self):
        """Create a user with a token."""
        self.user = get_user_model().objects.create_user("lb", password="p")  # noqa: S106

    def test_playing_now_is_forwarded_when_a_token_is_set(self):
        """The same body goes on to ListenBrainz; with no token nothing is sent."""
        body = json.dumps({"listen_type": "playing_now", "payload": [ITEM]})
        sent = []
        with (
            override_settings(LISTENBRAINZ_TOKEN="t"),  # noqa: S106
            mock.patch.object(relay, "_post", side_effect=sent.append),
            mock.patch.object(relay.threading, "Thread") as thread,
        ):
            thread.side_effect = lambda target, args, **_kw: mock.Mock(
                start=lambda: target(*args)
            )
            self.client.post(
                "/1/submit-listens",
                body,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Token {self.user.token}",
            )
        self.assertEqual(len(sent), 1)
        with (
            override_settings(LISTENBRAINZ_TOKEN=""),
            mock.patch.object(relay.threading, "Thread") as thread,
        ):
            relay.forward(self.user, b"{}")
        thread.assert_not_called()

    def test_sync_pages_until_empty(self):
        """Pages are requested oldest first and recorded once."""
        later = {**ITEM, "listened_at": 1796000100}
        pages = [[ITEM, later], [later], []]
        get = mock.Mock()
        get.return_value.json.side_effect = [
            {"payload": {"listens": page}} for page in pages
        ]
        counts = relay.sync(self.user, "lb", "t", get=get)
        self.assertEqual(counts["new"], 2)
        self.assertEqual(Listen.objects.count(), 2)
        self.assertEqual(get.call_args_list[1].kwargs["params"]["min_ts"], 1796000100)
