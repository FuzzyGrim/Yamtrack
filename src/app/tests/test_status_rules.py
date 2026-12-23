"""Status and date rules: what a status offers, and when an end date is allowed."""

from django.contrib.auth import get_user_model
from django.test import TestCase

from app import config
from app.forms import GameForm, MovieForm
from app.mixins import disable_fetch_releases
from app.models import NO_END_STATUSES, Game, Item, MediaTypes, Movie, Status


def _item(media_type, media_id):
    return Item.objects.create(
        media_id=media_id,
        source="manual",
        media_type=media_type,
        title=f"{media_type} {media_id}",
        image="x",
    )


class StatusesPerType(TestCase):
    """Each media type offers only the statuses that belong to it."""

    def test_game_offers_play_plan_and_owned_statuses(self):
        """A game can be played, planned or only owned."""
        values = [v for v, _label in config.statuses_for(MediaTypes.GAME.value)]
        self.assertEqual(
            values,
            [
                "In progress",
                "Paused",
                "Dropped",
                "Completed",
                "Endless",
                "Planning",
                "Backlog",
                "Wishlist",
                "Owned",
            ],
        )

    def test_game_calls_in_progress_playing(self):
        """The label for a game is Playing."""
        labels = dict(config.statuses_for(MediaTypes.GAME.value))
        self.assertEqual(str(labels["In progress"]), "Playing")

    def test_other_types_keep_the_basic_five(self):
        """A movie has no owned, backlog or endless status."""
        values = {v for v, _label in config.statuses_for(MediaTypes.MOVIE.value)}
        self.assertEqual(
            values, {"In progress", "Completed", "Planning", "Paused", "Dropped"}
        )

    def test_no_status_offered_is_missing_a_config(self):
        """Every offered status has a colour and icon entry."""
        for media_type in MediaTypes.values:
            for value, _label in config.statuses_for(media_type):
                self.assertIsNotNone(config.get_status_config(value), value)


class EndDateRules(TestCase):
    """A status without an end never asks for one and drops a stale one."""

    START = "2024-05-01"
    STALE_END = "2024-01-01"  # before the start: invalid on its face

    def _movie_form(self, status):
        data = {
            "media_type": "movie",
            "source": "manual",
            "media_id": "1",
            "status": status,
            "start_date": self.START,
            "end_date": self.STALE_END,
            "notes": "",
        }
        return MovieForm(data)

    def test_statuses_without_an_end_ignore_a_stale_end_date(self):
        """Moving to Endless with an old invalid end date is accepted and cleared."""
        for status in NO_END_STATUSES:
            form = self._movie_form(status)
            if status not in dict(config.statuses_for("movie")):
                continue  # not offered for movies: the field rejects it first
            self.assertTrue(form.is_valid(), (status, form.errors))
            self.assertIsNone(form.cleaned_data["end_date"], status)

    def test_completed_still_rejects_an_end_before_the_start(self):
        """A finished item cannot end before it began."""
        form = self._movie_form("Completed")
        self.assertFalse(form.is_valid())
        self.assertIn("end_date", form.errors)

    def test_game_endless_from_playing_with_stale_dates(self):
        """The reported case: a game moved from Playing to Endless."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        with disable_fetch_releases():
            game = Game.objects.create(
                item=_item("game", "1"),
                user=user,
                status="In progress",
                start_date=None,
                end_date=None,
            )
        data = {
            "media_type": "game",
            "source": "manual",
            "media_id": "1",
            "instance_id": str(game.id),
            "status": "Endless",
            "progress": "1:00",
            "start_date": self.START,
            "end_date": self.STALE_END,
            "notes": "",
        }
        form = GameForm(data, instance=game)
        self.assertTrue(form.is_valid(), form.errors)
        with disable_fetch_releases():
            form.save()
        game.refresh_from_db()
        self.assertEqual(game.status, "Endless")
        self.assertIsNone(game.end_date)

    def test_game_form_rejects_a_status_the_list_does_not_have(self):
        """A status outside the game list is refused."""
        data = {
            "media_type": "game",
            "source": "manual",
            "media_id": "2",
            "status": "Watching",
            "progress": "0:00",
            "notes": "",
        }
        form = GameForm(data)
        self.assertFalse(form.is_valid())
        self.assertIn("status", form.errors)

    def test_model_save_clears_end_date_for_endless(self):
        """Any code path that sets Endless leaves no end date behind."""
        user = get_user_model().objects.create_user("v", password="p")  # noqa: S106
        with disable_fetch_releases():
            movie = Movie.objects.create(
                item=_item("movie", "3"),
                user=user,
                status=Status.PAUSED.value,
            )
            movie.end_date = movie.created_at
            movie.save()
            movie.status = Status.ENDLESS.value
            movie.save()
        movie.refresh_from_db()
        self.assertIsNone(movie.end_date)
