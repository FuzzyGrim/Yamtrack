"""The share card is a 1:1 PNG of your own tracked item, comment and stars included."""

import io
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from app import share_card
from app.models import (
    Game,
    GameRecord,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)


class ShareCardTests(TestCase):
    """Render, fit the comment, and keep other users out."""

    def setUp(self):
        """Create a user with one scored, commented movie; no provider calls."""
        patch = mock.patch(
            "app.providers.services.get_media_metadata",
            return_value={"max_progress": 1},
        )
        patch.start()
        self.addCleanup(patch.stop)
        self.user = get_user_model().objects.create_user(username="joy", password="x")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Deadpool",
            image="https://example.invalid/c.jpg",
        )
        self.movie = Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.COMPLETED.value,
            score=9,
            notes="**Loud**, rude and *great*. " * 6,
        )

    def _png(self, media, user):
        cover = Image.new("RGB", (200, 300), (120, 40, 40))
        with mock.patch.object(share_card, "_fetch_cover", return_value=cover):
            return Image.open(io.BytesIO(share_card.render(media, user)))

    def test_square(self):
        """The card is 1080 by 1080."""
        self.assertEqual(self._png(self.movie, self.user).size, (1080, 1080))

    def test_without_cover_comment_or_score(self):
        """A bare record still renders."""
        self.movie.notes, self.movie.score = "", None
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            image = Image.open(io.BytesIO(share_card.render(self.movie, self.user)))
        self.assertEqual(image.size, (1080, 1080))

    def test_long_comment_gets_smaller_text(self):
        """A short comment is set bigger than a long one."""
        draw = share_card.ImageDraw.Draw(Image.new("RGB", (10, 10)))
        args = ("Bold", (900, 300), (76, 26))
        short = share_card._fit(draw, "Great.", *args)[2]
        long = share_card._fit(draw, "word " * 300, *args)[2]
        self.assertGreater(short, long)
        self.assertEqual(
            share_card._fit(draw, "word " * 3000, *args)[1][-1][-1][0],
            share_card.ELLIPSIS,
        )

    def test_markdown_is_stripped(self):
        """Markup does not show up on the card."""
        self.assertEqual(share_card._plain("**a** [b](http://x) # c"), "a b # c")

    def test_view_owner_only(self):
        """The owner gets a PNG, download sets attachment, others get 404."""
        self.user.rating_scale = "5"
        self.user.save()
        url = reverse("share_card", args=["movie", self.movie.id])
        self.client.force_login(self.user)
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            res = self.client.get(url)
            self.assertEqual(res["Content-Type"], "image/png")
            self.assertIn("inline", res["Content-Disposition"])
            res = self.client.get(url + "?download=1")
            self.assertIn(
                'attachment; filename="Deadpool - 4.5 of 5.png"',
                res["Content-Disposition"],
            )
        other = get_user_model().objects.create_user(username="eve", password="x")  # noqa: S106
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_spoiler_toggle(self):
        """Show-spoilers cards drop the markers and rename the file."""
        self.movie.notes = "Fun. ||The twist is Vanessa lives|| ok"
        self.movie.save()
        url = reverse("share_card", args=["movie", self.movie.id])
        self.client.force_login(self.user)
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            hidden = self.client.get(url + "?download=1")
            shown = self.client.get(url + "?download=1&spoilers=show")
        self.assertIn("(spoilers)", shown["Content-Disposition"])
        self.assertNotIn("(spoilers)", hidden["Content-Disposition"])
        self.assertNotEqual(hidden.content, shown.content)

    def test_story_is_nine_by_sixteen(self):
        """The story card is 1080 by 1920 and the name says so."""
        url = reverse("share_card", args=["movie", self.movie.id])
        self.client.force_login(self.user)
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            res = self.client.get(url + "?download=1&ratio=story")
        self.assertEqual(Image.open(io.BytesIO(res.content)).size, (1080, 1920))
        self.assertIn("(story)", res["Content-Disposition"])

    def test_every_font_draws_the_card_differently(self):
        """Each font file loads in both weights and shapes."""
        cards = {}
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            for font in share_card.FONT_CHOICES:
                cards[font] = share_card.render(self.movie, self.user, font=font)
        self.assertEqual(len(set(cards.values())), len(share_card.FONT_CHOICES))

    def test_japanese_text_gets_the_cjk_font(self):
        """Kana and kanji pick the CJK subset, plain Latin keeps Noto Sans."""
        kana = chr(0x30B0) + chr(0x30EC)
        self.assertTrue(share_card._has_cjk("a " + kana))
        self.assertFalse(share_card._has_cjk("Plain title"))
        draw = share_card.ImageDraw.Draw(Image.new("RGB", (10, 10)))
        wide = draw.textlength(kana, font=share_card._font("Bold", 40, kana))
        self.assertGreater(wide, 60)  # two real glyphs, not two empty boxes

    def test_cover_keeps_its_shape(self):
        """A square album cover is not stretched into the 2:3 poster box."""
        self.assertEqual(share_card._contain((500, 500), (280, 420)), (280, 280))
        self.assertEqual(share_card._contain((200, 300), (280, 420)), (280, 420))
        square = Image.new("RGB", (400, 400), (200, 40, 40))
        with mock.patch.object(share_card, "_fetch_cover", return_value=square):
            image = Image.open(io.BytesIO(share_card.render(self.movie, self.user)))
        self.assertEqual(image.size, (1080, 1080))

    def test_game_card_shows_id_and_play_time(self):
        """A game card has the account ID or username and hours above the comment."""
        item = Item.objects.create(
            media_id="9",
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title="Crossout",
            image="x",
        )
        game = Game.objects.create(
            item=item, user=self.user, status=Status.IN_PROGRESS.value
        )
        game.progress = 125  # minutes; the mocked provider would clamp a save
        GameRecord.objects.create(
            user=self.user,
            item=item,
            kind=GameRecord.Kind.ACCOUNT,
            fields=[["Platform", "Steam"], ["Username", "DarthDemono"]],
        )
        self.assertEqual(
            share_card.game_facts(game, self.user),
            ["Username: DarthDemono", "Played 2h 05min"],
        )

    def test_long_comment_is_kept_whole_on_taller_card(self):
        """A comment too long for 1:1 moves to the 9:16 height, never an ellipsis."""
        self.movie.notes = "A long thought about this film. " * 120
        image = Image.open(io.BytesIO(share_card.render(self.movie, self.user)))
        self.assertGreaterEqual(image.height, 1920)
        self.movie.notes = "Short."
        image = Image.open(io.BytesIO(share_card.render(self.movie, self.user)))
        self.assertEqual(image.size, (1080, 1080))

    def test_punctuation_outside_tags_stays_visible(self):
        """A comma after a hidden run is plain text, with the spoiler words masked."""
        tokens = share_card._tokens("RIP ||Vision||, ||Thor||. ok")
        self.assertEqual(
            tokens,
            [("RIP", "000"), ("Vision,", "1111110"), ("Thor.", "11110"), ("ok", "00")],
        )

    def test_revealed_text_sits_where_the_bars_were(self):
        """Hidden and shown cards share one layout, so nothing moves on reveal."""
        self.movie.notes = "RIP ||Vision||, ||Thor and Loki||. Great film, ||end|| ok"
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            both = [
                Image.open(
                    io.BytesIO(share_card.render(self.movie, self.user, spoilers=s))
                ).size
                for s in (False, True)
            ]
        self.assertEqual(both[0], both[1])

    def test_story_keeps_clear_of_the_instagram_bars(self):
        """Nothing but background sits in the top and bottom bands of a story."""
        self.movie.notes = "Short."
        with mock.patch.object(share_card, "_fetch_cover", return_value=None):
            image = Image.open(
                io.BytesIO(share_card.render(self.movie, self.user, story=True))
            ).convert("RGB")
        for y in (20, 120, 240, 1700, 1800, 1900):
            row = {image.getpixel((x, y)) for x in range(0, 1080, 40)}
            self.assertLess(len(row), 4, y)  # smooth gradient only

    def test_spoilers_are_hidden(self):
        """||x|| words get a 1 mask; a lone || stays text."""
        tokens = share_card._tokens("a ||secret plot|| b")
        self.assertEqual(
            tokens, [("a", "0"), ("secret", "111111"), ("plot", "1111"), ("b", "0")]
        )
        lone = share_card._tokens("a || b")
        self.assertFalse(any("1" in mask for _, mask in lone))


class EpisodeCardTests(TestCase):
    """An episode with a rating and comment gets a card; others cannot see it."""

    def test_episode_card(self):
        """The owner gets a 1:1 PNG with the episode number; a stranger gets 404."""
        meta = {
            "max_progress": 3,
            "title": "Show",
            "image": "x",
            "details": {"seasons": 1},
            "episodes": [{"episode_number": n, "image": "x"} for n in (1, 2, 3)],
            "season/1": {"episodes": [1, 2, 3], "image": "x"},
        }
        with mock.patch("app.providers.services.get_media_metadata", return_value=meta):
            user = get_user_model().objects.create_user(username="ep", password="x")  # noqa: S106
            season = Season.objects.create(
                item=Item.objects.create(
                    media_id="9",
                    source=Sources.TMDB.value,
                    media_type=MediaTypes.SEASON.value,
                    title="Show",
                    image="https://example.invalid/c.jpg",
                    season_number=1,
                ),
                user=user,
                status=Status.IN_PROGRESS.value,
            )
            episode = season.watch(2, None, "Best one.", 9)
        self.assertEqual(share_card._part(episode.item), " S1E2")
        cover = Image.new("RGB", (320, 180), (40, 40, 120))
        with mock.patch.object(share_card, "_fetch_cover", return_value=cover):
            png = Image.open(io.BytesIO(share_card.render(episode, user)))
        self.assertEqual(png.size, (1080, 1080))
        url = reverse("share_card", args=["episode", episode.id])
        self.client.force_login(
            get_user_model().objects.create_user(username="x", password="x")  # noqa: S106
        )
        self.assertEqual(self.client.get(url).status_code, 404)
