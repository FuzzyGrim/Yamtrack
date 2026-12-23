"""Add-ons are found by title, linked to a base game, and hidden from the library."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ownership import addons
from ownership.models import Entitlement
from relations.models import Relation


class Titles(SimpleTestCase):
    """Title rules."""

    def test_looks_like_addon(self):
        """DLC words mark an add-on; plain titles do not."""
        self.assertTrue(addons.looks_like_addon("Hades Original Soundtrack"))
        self.assertTrue(addons.looks_like_addon("Cities: Skylines - Season Pass"))
        self.assertFalse(addons.looks_like_addon("Hades"))

    def test_parent_is_the_longest_prefix(self):
        """The base game is the longest other title the add-on starts with."""
        titles = {"Civ", "Civ VI", "Civ VI Gathering Storm Expansion"}
        self.assertEqual(
            addons.parent_for("Civ VI Gathering Storm Expansion", titles), "Civ VI"
        )

    def test_parent_by_head_before_a_dash(self):
        """A dash splits the base title from the add-on name."""
        self.assertEqual(
            addons.parent_for("Hades - Soundtrack", {"Hades", "Hades - Soundtrack"}),
            "Hades",
        )

    def test_no_parent(self):
        """An add-on with no base game stays unmatched."""
        self.assertIsNone(addons.parent_for("Foo Soundtrack", {"Foo Soundtrack"}))


class Library(TestCase):
    """The command and the library page."""

    def setUp(self):
        """Hold a base game and its soundtrack."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.base = Work.objects.create(kind=Kind.GAME, title="Hades")
        self.ost = Work.objects.create(kind=Kind.GAME, title="Hades Soundtrack")
        for i, w in enumerate((self.base, self.ost)):
            Entitlement.objects.create(
                user=self.user, work=w, source="t", source_ref=str(i), store="gog"
            )

    def test_dry_run_changes_nothing_then_apply_links(self):
        """The command is safe to repeat."""
        out = StringIO()
        call_command("link_addons", stdout=out)
        self.assertEqual(Relation.objects.count(), 0)
        call_command("link_addons", "--apply", stdout=out)
        call_command("link_addons", "--apply", stdout=out)
        rel = Relation.objects.get()
        self.assertEqual((rel.from_work, rel.to_work), (self.ost, self.base))

    def test_library_hides_addons_by_default(self):
        """Add-ons leave the main library and have their own filter."""
        call_command("link_addons", "--apply", stdout=StringIO())
        page = self.client.get(reverse("ml_library"))
        self.assertContains(page, "Hades")
        self.assertNotContains(page, "Hades Soundtrack")
        page = self.client.get(reverse("ml_library"), {"filter": "addons"})
        self.assertContains(page, "Hades Soundtrack")

    def test_kind_filter(self):
        """Only the chosen kind is listed."""
        Entitlement.objects.create(
            user=self.user,
            work=Work.objects.create(kind=Kind.BOOK, title="Dune"),
            source="t",
            source_ref="b",
            store="local",
        )
        page = self.client.get(reverse("ml_library"), {"kind": "book"})
        self.assertContains(page, "Dune")
        self.assertNotContains(page, "Hades")

    def test_guess_is_queued_and_listed_under_the_base_game(self):
        """A title guess waits for review and shows on both pages."""
        call_command("link_addons", "--apply", stdout=StringIO())
        self.assertEqual(Relation.objects.get().status, Relation.Status.SUGGESTED)
        page = self.client.get(reverse("ml_review"))
        self.assertContains(page, "Hades Soundtrack")
        page = self.client.get(reverse("ml_work", args=[self.base.id]))
        self.assertContains(page, "Add-ons and editions")
        self.assertContains(page, "Hades Soundtrack")

    def test_editions_of_other_media(self):
        """A film edition is proposed under the film, within its own kind."""
        film = Work.objects.create(kind=Kind.MOVIE, title="Alien")
        cut = Work.objects.create(kind=Kind.MOVIE, title="Alien: Director's Cut")
        other = Work.objects.create(kind=Kind.MOVIE, title="Aliens Special Edition")
        linked, unmatched = addons.link([film, cut, other], apply=True)
        self.assertEqual(linked, [(cut.title, film.title)])
        self.assertEqual(unmatched, [other.title])
        self.assertNotIn(cut, addons.addon_works(accepted_only=True))
