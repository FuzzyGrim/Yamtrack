from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog import details
from catalog.models import BookDetail, FieldClaim, Kind, Work
from ledger import suggest
from ledger.models import Fit
from social import wants


class FitAndDetailTests(TestCase):
    """Mood and length suggestions, board game, visual novel and OMDb facts."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user("f", password="p")  # noqa: S106
        self.client.force_login(self.user)

    def test_mood_and_length(self):
        """Only works marked with the mood and fitting the length are offered."""
        book = Work.objects.create(kind=Kind.BOOK, title="Short book")
        BookDetail.objects.create(work=book, pages=100)
        game = Work.objects.create(kind=Kind.GAME, title="Long game")
        wants.add_want(self.user, book)
        wants.add_want(self.user, game)
        self.client.post(
            reverse("ml_fit", args=[game.id]),
            {"hours": "40", "mood": ["epic", "nonsense"]},
        )
        self.assertEqual(Fit.objects.get().moods, ["epic"])
        short = suggest.what_next(self.user, length="short")
        self.assertEqual([r["work"] for r in short], [book])
        epic = suggest.what_next(self.user, mood="epic", length="long")
        self.assertEqual([r["work"] for r in epic], [game])
        self.assertContains(
            self.client.get(reverse("ml_what_next"), {"mood": "epic"}), "Long game"
        )
        self.client.post(reverse("ml_fit", args=[game.id]), {"hours": "nan"})
        self.assertEqual(Fit.objects.get().minutes, 2400)

    def test_board_game_and_visual_novel(self):
        """Both are saved from the work page and mark the work with a facet."""
        game = Work.objects.create(kind=Kind.GAME, title="Catan")
        url = reverse("ml_facets", args=[game.id])
        self.client.post(
            url, {"detail": "boardgame", "min_players": "3", "minutes": "90"}
        )
        post = mock.Mock()
        post.return_value.json.return_value = {
            "results": [
                {"id": "v17", "length_minutes": 1800, "developers": [{"name": "Dev"}]}
            ]
        }
        game.refresh_from_db()
        details.fill_visual_novel(game, "v17", post)
        game.refresh_from_db()
        self.assertEqual(game.facets, ["board_game", "visual_novel"])
        self.assertEqual(game.boardgame.min_players, 3)
        self.assertEqual(game.visual_novel.developers, "Dev")
        self.assertEqual(post.call_args.kwargs["json"]["filters"], ["id", "=", "v17"])
        page = self.client.get(reverse("ml_work", args=[game.id]))
        self.assertContains(page, "Visual novel details")

    @override_settings(OMDB_API_KEY="k")
    def test_omdb(self):
        """Ratings are stored as claims and the key never reaches an error."""
        film = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        get = mock.Mock()
        get.return_value.json.return_value = {
            "Response": "True",
            "imdbID": "tt0113277",
            "Ratings": [{"Source": "Internet Movie Database", "Value": "8.3/10"}],
        }
        self.assertEqual(details.fill_omdb(film, get), 1)
        self.assertEqual(FieldClaim.objects.get().field, "imdb_rating")
        self.assertEqual(film.external_ids.get().value, "tt0113277")
        get.return_value.ok = False
        get.return_value.status_code = 401
        with self.assertRaisesMessage(ValueError, "401"):
            details.fill_omdb(film, get)
