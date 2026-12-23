"""Reported bugs: rating scale, save feedback, add-ons, seasons and end dates."""

import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.forms import get_form_class, stored_score
from app.models import Game, Item, MediaTypes, Sources, Status
from catalog.models import Kind, Work
from relations.models import Relation


def _game(user, media_id, title, **fields):
    item = Item.objects.create(
        media_id=media_id,
        source=Sources.MANUAL.value,
        media_type=MediaTypes.GAME.value,
        title=title,
        image="http://example.com/x.jpg",
    )
    work = Work.objects.create(kind=Kind.GAME, title=title, item=item)
    return Game.objects.create(item=item, user=user, **fields), work


class ReportedBugs(TestCase):
    """One check per reported bug."""

    def setUp(self):
        """Log in a user with one rated game; the default scale is 5 stars."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.game, self.work = _game(
            self.user,
            "1",
            "Base",
            status=Status.IN_PROGRESS.value,
            score=Decimal("7.3"),
        )

    def _form_data(self, **data):
        item = self.game.item
        return {
            "instance_id": self.game.id,
            "media_id": item.media_id,
            "source": item.source,
            "media_type": item.media_type,
            "status": Status.IN_PROGRESS.value,
            "progress": "0",
            **data,
        }

    def _save(self, score):
        data = self._form_data(score=score, score_scale="5")
        response = self.client.post(reverse("media_save"), data, follow=True)
        self.game.refresh_from_db()
        return response

    def test_typed_stars_are_stored_on_ten_and_unchanged_ones_kept(self):
        """4.5 stars stores 9; resubmitting the shown value never rounds."""
        self._save("3.5")
        self.assertEqual(self.game.score, Decimal("7.3"))
        response = self._save("4.5")
        self.assertEqual(self.game.score, Decimal(9))
        self.assertContains(response, "Saved.")
        self.assertEqual(
            stored_score({"score": "x", "score_scale": "5"})["score"], "-1"
        )

    def test_detail_page_shows_the_chosen_scale(self):
        """The game page shows stars out of 5, not out of 10."""
        self.user.rating_scale = "5"
        self.user.save()
        item = self.game.item
        response = self.client.get(
            reverse(
                "media_details",
                args=[item.source, item.media_type, item.media_id, "base"],
            )
        )
        self.assertContains(response, "/5</span>")
        self.assertNotContains(response, ">/10</span>")

    def test_quick_score_shows_a_toast(self):
        """A quick rating answers with the saved trigger."""
        response = self.client.post(
            reverse("update_media_score", args=["game", self.game.id]), {"score": "8"}
        )
        self.assertEqual(json.loads(response["HX-Trigger"]), {"ml:saved": "Saved."})

    def test_add_ons_stay_out_of_the_game_list(self):
        """A linked add-on is not a row and is not counted."""
        _extra, work = _game(self.user, "2", "Base Soundtrack")
        Relation.objects.create(
            from_work=work, to_work=self.work, type=Relation.Type.ADDON
        )
        response = self.client.get(reverse("medialist", args=["u", "game"]))
        self.assertEqual(
            [m.item.title for m in response.context["media_list"]], ["Base"]
        )
        self.assertEqual(response.context["status_tabs"][0][2], 1)

    def test_visitor_menu_has_no_season_list(self):
        """Seasons live under their show, so no menu offers them on their own."""
        self.user.season_enabled = True
        self.user.nav_prefs = {"_empty": "show"}
        self.user.profile_private = False
        self.user.save()
        visitor = get_user_model().objects.create_user(username="visitor")
        self.client.force_login(visitor)  # their own menu links to /visitor/
        response = self.client.get(reverse("public_home", args=["u"]))
        self.assertContains(response, reverse("medialist", args=["u", "tv"]))
        self.assertNotContains(response, reverse("medialist", args=["u", "season"]))

    def test_endless_game_drops_a_stale_end_date(self):
        """Moving to Endless does not ask for a valid end date."""
        data = self._form_data(
            status=Status.ENDLESS.value,
            start_date="2026-05-02",
            end_date="2026-01-01",
        )
        form = get_form_class(MediaTypes.GAME.value)(data, instance=self.game)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["end_date"])
