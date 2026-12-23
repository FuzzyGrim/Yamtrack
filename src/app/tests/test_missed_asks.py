from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import TV, Game, Item, Manga, MediaTypes, Season, Sources, Status
from app.templatetags import app_tags
from listens.models import Artist
from ownership.models import Entitlement


class MissedAsksTests(TestCase):
    """Small asks that had no code: counts, scales, music search, range rating."""

    def setUp(self):
        """Create a user on the five star scale."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
            rating_scale="5",
        )
        self.client.force_login(self.user)

    def item(self, media_type, season=None):
        """Make a manual item."""
        return Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=media_type,
            title="T",
            image="http://example.com/i.jpg",
            season_number=season,
        )

    def test_finished_titles_drop_the_count_but_games_keep_play_time(self):
        """A completed manga shows no count; a completed game shows its hours."""
        done = Status.COMPLETED.value
        manga = Manga(item=self.item(MediaTypes.MANGA.value), progress=10, status=done)
        self.assertFalse(app_tags.show_progress(manga))
        manga.status = Status.IN_PROGRESS.value
        self.assertTrue(app_tags.show_progress(manga))
        game = Game(item=self.item(MediaTypes.GAME.value), progress=90, status=done)
        self.assertTrue(app_tags.show_progress(game))

    def test_add_by_hand_and_popup_read_the_users_scale(self):
        """4 out of 5 is stored as 8, typed by hand or in the popup."""
        self.assertContains(self.client.get(reverse("create_entry")), 'max="5"')
        self.client.post(
            reverse("create_entry"),
            {
                "media_type": MediaTypes.MOVIE.value,
                "title": "Hand",
                "status": Status.COMPLETED.value,
                "score": "4",
                "score_scale": "5",
            },
        )
        movie = self.user.movie_set.get()
        self.assertEqual(movie.score, 8)

        url = reverse("update_media_score", args=["movie", movie.id])
        self.client.post(url, {"score": "3.5", "score_scale": "5"})
        movie.refresh_from_db()
        self.assertEqual(movie.score, 7)
        bad = self.client.post(url, {"score": "9", "score_scale": "5"})
        self.assertEqual(bad.status_code, 400)

    def test_main_search_has_music(self):
        """The Music choice finds your artists."""
        Artist.objects.create(user=self.user, name="Yorushika", key="yorushika")
        response = self.client.get(
            reverse("search"), {"media_type": "music", "q": "yoru"}
        )
        self.assertContains(response, "Yorushika")
        self.assertContains(response, "value: 'music'")

    def test_library_plus_adds_an_owned_game(self):
        """The Library "+" records ownership."""
        self.assertContains(
            self.client.get(reverse("ml_library")), reverse("ml_library_add")
        )
        self.client.post(reverse("ml_library_add"), {"title": "Hades"})
        self.assertEqual(Entitlement.objects.get().work.title, "Hades")

    def test_one_rating_for_a_range_of_seasons(self):
        """S1 to S2 get the rating; S3 is left alone."""
        with mock.patch("events.tasks.reload_calendar.delay"):
            tv = TV.objects.create(
                user=self.user,
                item=self.item(MediaTypes.TV.value),
                status=Status.PLANNING.value,
            )
            for number in (1, 2, 3):
                Season.objects.create(
                    user=self.user,
                    item=self.item(MediaTypes.SEASON.value, number),
                    related_tv=tv,
                    status=Status.PLANNING.value,
                )
        response = self.client.post(
            reverse("show_commentary", args=[tv.id]),
            {"action": "apply", "from": "1", "to": "2", "score": "4.5"},
        )
        self.assertContains(response, "Saved to 2")
        scores = tv.seasons.order_by("item__season_number").values_list(
            "score", flat=True
        )
        self.assertEqual(list(scores), [9, 9, None])
