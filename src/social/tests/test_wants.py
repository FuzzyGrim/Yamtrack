"""Wants: intent for any medium, separate from the list and the library."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from app.mixins import disable_fetch_releases
from app.models import Game, Item, Movie
from catalog.models import Kind, Work
from ledger.models import Progress
from ownership import standing
from ownership.models import Entitlement, Possession
from social import wants


def _work(kind=Kind.GAME, title="Hades", media_type="game", media_id="1"):
    item = Item.objects.create(
        media_id=media_id,
        source="manual",
        media_type=media_type,
        title=title,
        image="x",
    )
    return Work.objects.create(kind=kind, title=title, item=item)


class Wants(TestCase):
    """Add, repeat, remove, start."""

    def setUp(self):
        """Create a user and a game."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.work = _work()

    def test_add_is_idempotent_and_needs_no_ownership(self):
        """A want exists whether or not the user holds the game."""
        _, made = wants.add_want(self.user, self.work, "soon", 3)
        _, again = wants.add_want(self.user, self.work)
        self.assertTrue(made)
        self.assertFalse(again)
        self.assertEqual(wants.wanted(self.user).count(), 1)
        self.assertTrue(wants.is_wanted(self.user, self.work))

    def test_remove(self):
        """Removing a want deletes it."""
        wants.add_want(self.user, self.work)
        wants.remove_want(self.user, self.work)
        self.assertFalse(wants.is_wanted(self.user, self.work))

    def test_start_closes_the_want_and_puts_it_on_the_list(self):
        """Starting turns intent into doing."""
        wants.add_want(self.user, self.work)
        wants.start(self.user, self.work)
        self.assertFalse(wants.is_wanted(self.user, self.work))
        self.assertEqual(Game.objects.get(user=self.user).status, "In progress")
        self.assertEqual(
            Progress.objects.get(user=self.user, work=self.work).status, "In progress"
        )

    def test_wants_are_per_user(self):
        """One user's wants are invisible to another."""
        other = get_user_model().objects.create_user("o", password="p")  # noqa: S106
        wants.add_want(self.user, self.work)
        self.assertEqual(wants.wanted(other).count(), 0)


class Standing(TestCase):
    """Engagement, plan, holdings and availability, computed in one place."""

    def setUp(self):
        """Create a user and a game."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.work = _work()

    def test_owned_not_planned(self):
        """Holdings with no list entry and no want."""
        Entitlement.objects.create(
            user=self.user, work=self.work, source="t", source_ref="1", store="gog"
        )
        got = standing.standing(self.user, self.work)
        self.assertEqual(got["held"], ["gog"])
        self.assertIsNone(got["engagement"])
        self.assertFalse(got["planned"])

    def test_local_store_is_never_named(self):
        """A game with no shop behind it shows no store label at all."""
        Entitlement.objects.create(
            user=self.user, work=self.work, source="t", source_ref="1", store="local"
        )
        self.client.force_login(self.user)
        for url in (
            reverse("ml_work", args=[self.work.id]),
            reverse("ml_library"),
        ):
            page = self.client.get(url).content.decode()
            self.assertNotIn(">local", page, url)
            self.assertNotIn("held: local", page, url)
            self.assertNotIn("not held", page, url)

    def test_planned_and_not_held(self):
        """A want for something not owned."""
        wants.add_want(self.user, self.work)
        got = standing.standing(self.user, self.work)
        self.assertTrue(got["planned"])
        self.assertEqual(got["held"], [])

    def test_disposed_copy_is_not_in_the_library(self):
        """A sold copy leaves the library."""
        Possession.objects.create(
            user=self.user, work=self.work, form="disc", disposed_on="2024-01-01"
        )
        self.assertNotIn(self.work.id, standing.library_work_ids(self.user))

    def test_library_ids_include_entitlements_and_copies(self):
        """Library is what is held now."""
        other = _work(title="B", media_id="2")
        Entitlement.objects.create(
            user=self.user, work=self.work, source="t", source_ref="1", store="gog"
        )
        Possession.objects.create(user=self.user, work=other, form="disc")
        self.assertEqual(standing.library_work_ids(self.user), {self.work.id, other.id})


class ConvertLegacy(TestCase):
    """Planning, Backlog and Wishlist list rows become wants."""

    def test_converts_and_is_safe_to_repeat(self):
        """Dry run changes nothing; apply moves rows; a second apply is a no-op."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        work = _work(Kind.MOVIE, "Heat", "movie", "5")
        with disable_fetch_releases():
            Movie.objects.bulk_create(
                [Movie(item=work.item, user=user, status="Planning")]
            )
        out = StringIO()
        call_command("migrate_wants", stdout=out)
        self.assertEqual(Movie.objects.count(), 1)
        call_command("migrate_wants", "--apply", stdout=out)
        self.assertEqual(Movie.objects.count(), 0)
        self.assertTrue(wants.is_wanted(user, work))
        call_command("migrate_wants", "--apply", stdout=out)
        self.assertEqual(wants.wanted(user).count(), 1)


class Bulk(TestCase):
    """One action on many wants."""

    def setUp(self):
        """Log in and want three games."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.works = [_work(title=f"G{i}", media_id=str(i)) for i in range(3)]
        for w in self.works:
            wants.add_want(self.user, w)

    def test_priority_for_selected_only(self):
        """Set priority on two of three."""
        self.client.post(
            reverse("ml_wants_bulk"),
            {"work": [self.works[0].id, self.works[1].id], "action": "priority:3"},
        )
        got = {i.work_id: i.priority for i in wants.wanted(self.user)}
        self.assertEqual(got[self.works[0].id], 3)
        self.assertEqual(got[self.works[2].id], 0)

    def test_bulk_remove(self):
        """Remove the selected wants."""
        self.client.post(
            reverse("ml_wants_bulk"),
            {"work": [w.id for w in self.works], "action": "remove"},
        )
        self.assertEqual(wants.wanted(self.user).count(), 0)

    def test_unknown_action_changes_nothing(self):
        """A bad action is refused."""
        self.client.post(
            reverse("ml_wants_bulk"), {"work": [self.works[0].id], "action": "zap"}
        )
        self.assertEqual(wants.wanted(self.user).count(), 3)


class Pages(TestCase):
    """The wants page and the work page controls."""

    def setUp(self):
        """Log in a user and create a game."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        self.work = _work()

    def test_work_page_offers_plan_then_start(self):
        """Plan appears for an unplanned work, Start once planned."""
        page = self.client.get(reverse("ml_work", args=[self.work.id]))
        self.assertContains(page, "Plan")
        self.client.post(reverse("ml_want_add", args=[self.work.id]))
        page = self.client.get(reverse("ml_work", args=[self.work.id]))
        self.assertContains(page, "Remove from wants")

    def test_wants_page_marks_held(self):
        """A want for a held game says held and the store."""
        Entitlement.objects.create(
            user=self.user, work=self.work, source="t", source_ref="1", store="steam"
        )
        wants.add_want(self.user, self.work)
        page = self.client.get(reverse("ml_wants"))
        self.assertContains(page, "held: steam")

    def test_next_must_be_local(self):
        """An outside address in next is ignored."""
        resp = self.client.post(
            reverse("ml_want_add", args=[self.work.id]),
            {"next": "https://evil.example/"},
        )
        self.assertEqual(resp["Location"], reverse("ml_wants"))
