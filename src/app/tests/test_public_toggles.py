"""Settings > Public pages: switched-off sections and fields stay with the owner."""

from datetime import UTC, datetime

from django.test import TestCase
from django.urls import reverse

from app.models import Game, GameRecord, Item, MediaTypes, Movie, Sources, Status
from catalog.backfill import work_for_item
from ledger.models import Opinion
from ownership.models import Entitlement
from social import privacy
from social.models import Audience, EntryShare
from users.models import User

PAGES = {
    "home": "public_home",
    "journal": "public_journal",
    "library": "public_library",
    "music": "public_music",
    "llms": "public_llms",
    "shared": "ml_shared",
    "feeds": "ml_feed",
}


class ToggleTests(TestCase):
    """Defaults keep everything public; each switch hides only its own thing."""

    def setUp(self):
        """One public user with a rated, dated, noted movie and game."""
        self.user = User.objects.create_user(
            username="joy",
            password="x",  # noqa: S106
            profile_private=False,
        )
        day = datetime(2024, 3, 9, tzinfo=UTC)
        self.items = {}
        for model, kind, source in (
            (Movie, MediaTypes.MOVIE, Sources.TMDB),
            (Game, MediaTypes.GAME, Sources.IGDB),
        ):
            item = Item.objects.create(
                media_id="1",
                source=source,
                media_type=kind,
                title=f"A {kind}",
                image="https://i.test/x.jpg",
            )
            # bulk_create: saving a completed entry would ask the provider
            entry = model(
                user=self.user,
                item=item,
                status=Status.COMPLETED,
                score=7.3,
                notes="secretwords",
                end_date=day,
            )
            model.objects.bulk_create([entry])
            self.items[kind] = item
        work = work_for_item(self.items[MediaTypes.MOVIE])
        EntryShare.objects.create(user=self.user, work=work, audience=Audience.PUBLIC)
        Opinion.objects.create(
            user=self.user, work=work, rating=4, review_md="reviewwords"
        )
        Entitlement.objects.create(user=self.user, work=work, store="steam")
        GameRecord.objects.create(
            user=self.user,
            item=self.items[MediaTypes.GAME],
            kind="account",
            title="acct",
            fields=[["Handle", "handlewords"]],
        )

    def _off(self, *keys):
        self.user.public_off = list(keys)
        self.user.save()

    def _get(self, name, *args):
        return self.client.get(reverse(name, args=["joy", *args]))

    def test_each_section_switches_off_for_strangers_only(self):
        """Every page is public by default and 404 once switched off."""
        for key, name in PAGES.items():
            self._off()
            self.client.logout()
            self.assertEqual(self._get(name).status_code, 200, key)
            self._off(key)
            self.assertEqual(self._get(name).status_code, 404, key)
        self._off(*privacy.PUBLIC_KEYS)
        self.client.force_login(self.user)
        for name in ("public_home", "public_music", "public_library", "ml_shared"):
            self.assertEqual(self._get(name).status_code, 200, name)

    def test_game_and_media_lists(self):
        """Game pages follow "game", every other list follows "media"."""
        game = self.items[MediaTypes.GAME].id
        self._off("game")
        self.assertEqual(self._get("public_game", game).status_code, 404)
        self.assertEqual(self._get("medialist", "game").status_code, 404)
        self.assertEqual(self._get("medialist", "movie").status_code, 200)
        self.assertNotContains(self._get("public_home"), "A game")
        self._off("media")
        self.assertEqual(self._get("medialist", "movie").status_code, 404)
        self.assertEqual(self._get("medialist", "game").status_code, 200)

    def test_fields(self):
        """Ratings, dates, notes and holdings leave the pages that printed them."""
        game = self.items[MediaTypes.GAME].id
        shown = self._get("medialist", "movie")
        self.assertContains(shown, "secretwords")
        self.assertContains(shown, "ml-fact-star")
        self.assertContains(shown, "<time")
        self.assertContains(self._get("public_game", game), "handlewords")
        self._off("ratings", "dates", "notes", "holdings")
        for response in (
            self._get("public_home"),
            self._get("medialist", "movie"),
            self._get("medialist", "game"),
            self._get("public_game", game),
            self._get("ml_shared"),
            self._get("ml_feed"),
        ):
            self.assertNotContains(response, "secretwords")
            self.assertNotContains(response, "reviewwords")
            self.assertNotContains(response, "handlewords")
            self.assertNotContains(response, "<time")
        self.assertNotContains(self._get("medialist", "movie"), "ml-fact-star")
        self.assertEqual(self._get("public_library").status_code, 404)

    def test_hidden_notes_cannot_be_searched(self):
        """A visitor's search does not match words the page leaves out."""
        url = reverse("medialist", args=["joy", "movie"]) + "?search=secretwords"
        self.assertContains(self.client.get(url), "A movie")
        self._off("notes")
        self.assertNotContains(self.client.get(url), "A movie")

    def test_feeds_need_sharing_too(self):
        """Switching shared entries off also closes the feed that carries them."""
        self._off("shared")
        self.assertEqual(self._get("ml_feed").status_code, 404)

    def test_private_profile_stays_private(self):
        """The switches never open a private profile."""
        self.user.profile_private = True
        self.user.save()
        for name in ("public_home", "public_music", "public_library"):
            self.assertEqual(self._get(name).status_code, 404, name)

    def test_settings_page(self):
        """Unticked boxes are stored as off, and the page is in the sidebar."""
        self.client.force_login(self.user)
        url = reverse("public_pages")
        self.assertContains(self.client.get(reverse("export_data")), url)
        self.client.post(url, {"show": ["home", "ratings"]})
        self.user.refresh_from_db()
        self.assertNotIn("home", self.user.public_off)
        self.assertIn("music", self.user.public_off)
