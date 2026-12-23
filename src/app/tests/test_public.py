"""The public side: home, music and llms.txt follow profile_private."""

from unittest import mock

from django.test import TestCase
from django.urls import reverse

from app import platforms
from app.models import (
    Anime,
    Game,
    GameRecord,
    Item,
    MediaTypes,
    Movie,
    Sources,
    Status,
)
from catalog.models import Work
from users.models import User


class PublicTests(TestCase):
    """Private profiles are 404 to visitors; public ones render."""

    def setUp(self):
        """Create a user."""
        self.user = User.objects.create_user(username="joy", password="x")  # noqa: S106

    def test_private_is_hidden(self):
        """A private profile is a 404 for an anonymous visitor."""
        for name in ("public_home", "public_music", "public_llms"):
            self.assertEqual(
                self.client.get(reverse(name, args=["joy"])).status_code, 404
            )

    def test_public_pages_render(self):
        """A public profile shows home, music and JSON-LD."""
        self.user.profile_private = False
        self.user.save()
        home = self.client.get(reverse("public_home", args=["joy"]))
        self.assertContains(home, "application/ld+json")
        self.assertEqual(
            self.client.get(reverse("public_music", args=["joy"])).status_code, 200
        )


class AeoTests(TestCase):
    """llms.txt and per-medium JSON-LD print only what the public home does."""

    def test_llms_and_types(self):
        """Hidden games stay out; a movie is typed as Movie."""
        user = User.objects.create_user(
            username="joy",
            password="x",  # noqa: S106
            profile_private=False,
        )
        for n, (model, kind, title, extra) in enumerate(
            [
                (Movie, MediaTypes.MOVIE, "Seen\n## Forged", {}),
                (Game, MediaTypes.GAME, "Secret game", {"hidden": True}),
            ]
        ):
            item = Item.objects.create(
                media_id=str(n),
                source=Sources.MANUAL.value,
                media_type=kind.value,
                title=title,
                image="x",
            )
            model.objects.create(
                item=item, user=user, status=Status.COMPLETED.value, **extra
            )
        text = self.client.get(reverse("public_llms", args=["joy"]))
        self.assertEqual(text["Content-Type"], "text/plain; charset=utf-8")
        self.assertContains(text, "- Seen ## Forged (movie,")
        self.assertNotContains(text, "Secret game")
        home = self.client.get(reverse("public_home", args=["joy"]))
        self.assertContains(home, '"@type": "Movie"')
        self.assertNotContains(home, "Secret game")


class JournalLibraryTests(TestCase):
    """The public Journal and Library follow privacy and hidden entries."""

    def test_private_journal_and_library_are_404(self):
        """Visitors get nothing from a private profile."""
        User.objects.create_user(username="joy", password="x")  # noqa: S106
        for name in ("public_journal", "public_library"):
            self.assertEqual(
                self.client.get(reverse(name, args=["joy"])).status_code, 404
            )

    def test_public_journal_overview_renders(self):
        """A public profile shows the period tabs."""
        user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        user.profile_private = False
        user.save()
        page = self.client.get(reverse("public_journal", args=["joy"]) + "?period=all")
        self.assertContains(page, "All time")
        self.assertEqual(
            self.client.get(reverse("public_library", args=["joy"])).status_code, 200
        )


class SystemGroupTests(TestCase):
    """PC covers Windows, Linux and macOS; unknown systems stay visible."""

    def test_groups_parse_and_filter(self):
        """Default groups: PC, Xbox, PlayStation; a Switch game is left out."""
        user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        self.client.login(username="joy", password="x")  # noqa: S106
        for n, (title, oses) in enumerate(
            [("Pc game", ",linux,"), ("Switch game", ",nintendo,"), ("Manual game", "")]
        ):
            item = Item.objects.create(
                media_id=str(n),
                source=Sources.MANUAL.value,
                media_type=MediaTypes.GAME.value,
                title=title,
                image="x",
                oses=oses,
            )
            Game.objects.create(item=item, user=user, status=Status.IN_PROGRESS.value)
        page = self.client.get(reverse("medialist", args=["joy", "game"]))
        self.assertContains(page, "Pc game")
        self.assertContains(page, "Manual game")
        self.assertNotContains(page, "Switch game")
        everything = self.client.get(
            reverse("medialist", args=["joy", "game"]) + "?os="
        )
        self.assertContains(everything, "Switch game")
        self.assertEqual(platforms.parse_groups("xbox, junk,pc"), ["pc", "xbox"])


class PublicGamesTests(TestCase):
    """The public Games pages show account details and honour hidden games."""

    def test_games_list_detail_and_hide(self):
        """A public game shows its account record; hiding removes it."""
        user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        user.profile_private = False
        user.save()
        item = Item.objects.create(
            media_id="5",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.GAME.value,
            title="Warframe",
            image="x",
        )
        game = Game.objects.create(
            item=item, user=user, status=Status.IN_PROGRESS.value
        )
        GameRecord.objects.create(
            user=user,
            item=item,
            kind="account",
            title="Account",
            fields=[["Username", "DarthDemono"]],
        )
        listing = self.client.get(reverse("medialist", args=["joy", "game"]))
        self.assertContains(listing, "DarthDemono")
        detail = self.client.get(reverse("public_game", args=["joy", item.pk]))
        self.assertContains(detail, "DarthDemono")
        self.client.login(username="joy", password="x")  # noqa: S106
        self.client.post(reverse("game_hide", args=[item.pk]))
        game.refresh_from_db()
        self.assertTrue(game.hidden)
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("public_game", args=["joy", item.pk])).status_code,
            404,
        )
        self.assertNotContains(
            self.client.get(reverse("medialist", args=["joy", "game"])), "Warframe"
        )


class AnimeLinkTests(TestCase):
    """An anime movie can be a special of a show; a show can be a season."""

    def setUp(self):
        """Keep the completed rows off the provider APIs."""
        patch = mock.patch(
            "app.providers.services.get_media_metadata",
            return_value={"max_progress": 1},
        )
        patch.start()
        self.addCleanup(patch.stop)

    def test_link_hides_child_and_blocks_loops(self):
        """The child leaves the list; linking back is refused."""
        user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        rows = []
        for n, title in enumerate(["One Piece", "Baron Omatsuri"], start=1):
            item = Item.objects.create(
                media_id=str(n),
                source=Sources.MAL.value,
                media_type=MediaTypes.ANIME.value,
                title=title,
                image="x",
            )
            Anime.objects.create(item=item, user=user, status=Status.COMPLETED.value)
            rows.append(item)
        show, movie = rows
        self.client.login(username="joy", password="x")  # noqa: S106
        done = self.client.post(
            reverse("anime_link", args=[movie.pk]),
            {"parent": show.pk, "kind": "special", "number": "1"},
        )
        self.assertContains(done, "S00E01")
        listing = self.client.get(
            reverse("medialist", args=["joy", "anime"]),
        )
        self.assertContains(listing, "One Piece")
        self.assertNotContains(listing, "Baron Omatsuri")
        loop = self.client.post(
            reverse("anime_link", args=[show.pk]),
            {"parent": movie.pk, "kind": "season"},
        )
        self.assertEqual(loop.status_code, 400)


class StatusColorTests(TestCase):
    """Untracked items have no status and must not break cards."""

    def test_empty_status_has_a_colour(self):
        """The details page lists related items that are not tracked yet."""
        from app.templatetags.app_tags import status_color  # noqa: PLC0415

        self.assertTrue(status_color(""))


class LibraryLinkTests(TestCase):
    """A tracked game with no store entry still shows in the library."""

    def test_played_game_without_store_is_listed(self):
        """Sekiro-like: tracked, no entitlement, still a library tile."""
        user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        item = Item.objects.create(
            media_id="9",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.GAME.value,
            title="Sekiro",
            image="x",
        )
        Game.objects.create(item=item, user=user, status=Status.COMPLETED.value)
        Work.objects.create(kind="game", title="Sekiro", item=item)
        self.client.login(username="joy", password="x")  # noqa: S106
        page = self.client.get(reverse("ml_library"))
        self.assertContains(page, "Sekiro")
        self.assertContains(page, "played")


class PlatformTests(TestCase):
    """IGDB platform names become filterable systems."""

    def test_buckets(self):
        """Windows and consoles are told apart."""
        got = platforms.buckets(["PC (Microsoft Windows)", "PlayStation 5", "Linux"])
        self.assertEqual(got, ["windows", "linux", "playstation"])
        self.assertEqual(platforms.pack(got), ",windows,linux,playstation,")
