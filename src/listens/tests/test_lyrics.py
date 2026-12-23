"""Lyric share cards against a fake Navidrome."""

from io import BytesIO
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from listens import lyrics
from listens.models import Take, Track
from listens.tests.test_music_system import make_listens

LONG = "word " * 100
SYNCED = [{"start": i, "value": v} for i, v in enumerate(["one", LONG, "歌" * 300])]
SYNCED += [{"start": 9, "value": "a || b"}, {"start": 10, "value": "five"}]


def fake(structured=SYNCED, plain=""):
    """Return a stand-in for covers.subsonic."""

    def call(path, **_params):
        body = {
            "search3": {
                "searchResult3": {
                    "song": [{"id": "s1", "title": "Song", "artist": "Badshah"}]
                }
            },
            "getLyricsBySongId": {
                "lyricsList": {
                    "structuredLyrics": [{"synced": True, "line": structured}]
                }
            },
            "getLyrics": {"lyrics": {"value": plain}},
            "getCoverArt": {},
        }[path]
        reply = mock.Mock(status_code=200, headers={})
        reply.json.return_value = {"subsonic-response": {"status": "ok", **body}}
        return reply

    return call


@override_settings(NAVIDROME_URL="http://nav", NAVIDROME_API_KEY="k")
class LyricCardTests(TestCase):
    """Pick lines, get a 9:16 PNG."""

    def setUp(self):
        """Create a signed-in user with one song."""
        self.user = get_user_model().objects.create_user("m", password="m")  # noqa: S106
        make_listens(self.user, 1)
        self.track = Track.objects.get()
        self.client.force_login(self.user)
        self.page = reverse("ml_lyrics", args=["m", self.track.pk])
        self.card = reverse("ml_lyrics_card", args=["m", self.track.pk])

    def get(self, url, server=None, **params):
        """Request a URL with the fake server in place."""
        with mock.patch("listens.covers.subsonic", server or fake()):
            return self.client.get(url, params, follow=True)

    def size(self, reply):
        """Return the size of the returned picture."""
        self.assertEqual(reply["Content-Type"], "image/png")
        return Image.open(BytesIO(reply.content)).size

    def test_card_is_story_shaped_with_long_lines_and_commentary(self):
        """Four long lines and a long take still fit one 9:16 page."""
        self.assertContains(self.get(self.page), "five")
        Take.objects.create(user=self.user, track=self.track, text="好" * 5000)
        for mode in ("lyrics", "commentary"):
            reply = self.get(self.card, line=[0, 1, 2, 3], mode=mode)
            self.assertEqual(self.size(reply), (1080, 1920))

    def test_your_words_are_a_box_of_their_own_and_grow_with_length(self):
        """Lyrics and commentary stay apart, and more words reach further down."""
        take = Take.objects.create(user=self.user, track=self.track, text="Short.")
        media, _cover = lyrics.card(self.track, ["one"], take.text)
        self.assertEqual((media.notes, media.aside), ("one", "Short."))
        long = "word " * 120
        self.assertEqual(lyrics.card(self.track, ["one"], long)[0].aside, long.strip())

        def lowest(text):
            """Return the lowest row the commentary box paints."""
            take.text = text
            take.save()
            reply = self.get(self.card, line=[0], mode="commentary")
            image = Image.open(BytesIO(reply.content)).convert("L")
            # the footer is below this and does not move
            column = [image.getpixel((70, y)) for y in range(1600)]
            return max(y for y, value in enumerate(column) if value != column[-1])

        self.assertLess(lowest("Short."), lowest("word " * 200))

    def test_font_is_picked_on_the_card_or_taken_from_preferences(self):
        """The asked font wins; without one, the saved preference is used."""
        plain = self.get(self.card, line=[0]).content
        picked = self.get(self.card, line=[0], font="serif").content
        self.assertNotEqual(plain, picked)
        self.client.post(reverse("preferences"), {"card_font": "serif"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.card_font, "serif")
        self.assertEqual(self.get(self.card, line=[0]).content, picked)
        self.assertEqual(self.get(self.card, line=[0], font="nope").content, picked)

    def test_server_enforces_the_line_limit(self):
        """Five lines, no lines and unknown lines give a message, not a card."""
        for lines in ([0, 1, 2, 3, 4], [], [99]):
            reply = self.get(self.card, line=lines)
            self.assertRedirects(reply, self.page)
            self.assertEqual(len(reply.context["messages"]), 1)

    def test_plain_fallback_none_and_down(self):
        """The older call is the fallback; nothing and a dead server show a message."""
        self.assertContains(
            self.get(self.page, fake([], "[00:01.00]plain line")), "> plain line<"
        )
        self.assertContains(self.get(self.page, fake([])), "No lyrics found")
        down = mock.Mock(side_effect=requests.ConnectionError)
        self.assertContains(self.get(self.page, down), "did not answer")
        self.assertContains(self.get(self.card, down, line=0), "did not answer")

    @override_settings(NAVIDROME_URL="")
    def test_hidden_without_navidrome(self):
        """No Navidrome, no page."""
        self.assertEqual(self.client.get(self.page).status_code, 404)
