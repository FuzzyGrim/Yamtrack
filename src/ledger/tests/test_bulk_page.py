"""The bulk edit page, the event entries, editions and the book category."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import activity
from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import BookDetail, Kind, Work
from ledger import services
from ledger.models import Plan
from social.models import EntryShare


class BulkPageTests(TestCase):
    """Preview, apply and undo change what the lists show."""

    def setUp(self):
        """One tracked movie that the ledger has not mirrored yet."""
        self.user = get_user_model().objects.create_user("u", password="x")  # noqa: S106
        self.client.force_login(self.user)
        item = Item.objects.create(
            media_id="949",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="http://example.com/a.jpg",
        )
        with patch("app.providers.services.get_media_metadata") as meta:
            meta.return_value = {"max_progress": 1}
            self.movie = Movie.objects.create(
                item=item, user=self.user, status=Status.IN_PROGRESS.value
            )

    def preview(self, **data):
        """Post the form and return the plan."""
        self.client.post(reverse("ml_bulk"), data)
        return Plan.objects.latest("id")

    def run_plan(self, plan, action):
        """Apply or undo."""
        self.client.post(reverse("ml_bulk_run", args=[plan.id, action]))
        self.movie.refresh_from_db()

    def test_apply_and_undo(self):
        """Status, rating and visibility move together and come back."""
        plan = self.preview(
            status="In progress",
            title="heat",
            set_status="Dropped",
            set_rating="4.0",
            set_visibility="friends",
        )
        self.assertEqual(len(plan.changes), 3)
        self.assertContains(
            self.client.get(reverse("ml_bulk") + f"?plan={plan.id}"), "3 changes"
        )
        self.run_plan(plan, "apply")
        self.assertEqual((self.movie.status, self.movie.score), ("Dropped", 8))
        self.assertEqual(EntryShare.objects.get().audience, "friends")
        self.run_plan(plan, "undo")
        self.assertEqual((self.movie.status, self.movie.score), ("In progress", None))
        self.assertFalse(EntryShare.objects.exists())

    def test_someone_elses_plan(self):
        """Another user can neither see nor run it."""
        plan = self.preview(set_status="Dropped")
        other = get_user_model().objects.create_user("o", password="x")  # noqa: S106
        self.client.force_login(other)
        url = reverse("ml_bulk") + f"?plan={plan.id}"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.run_plan(plan, "apply")
        self.assertEqual(self.movie.status, "In progress")

    def test_events_in_the_journal(self):
        """Journal lists logs and bulk edits; Home keeps only what you did."""
        work = (
            Work.objects.get(item=self.movie.item)
            if Work.objects.filter(item=self.movie.item).exists()
            else Work.objects.create(kind=Kind.MOVIE, title="Heat")
        )
        services.log_experience(self.user, work, review="great heist")
        self.run_plan(self.preview(set_status="Paused"), "apply")
        events = [e["event"] for e in activity.recent(self.user, 20) if "event" in e]
        self.assertIn("great heist", [e["words"] for e in events])
        self.assertNotIn("Bulk edit", [e["title"] for e in events])
        self.assertContains(self.client.get(reverse("journal")), "Bulk edit")

    def test_editions_and_category(self):
        """A film gets an edition, a book gets a category that filters."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Ran")
        url = reverse("ml_edition", args=[work.id])
        self.client.post(url, {"title": "Extended cut"})
        self.assertEqual(work.editions.get().title, "Extended cut")
        self.client.post(url, {"remove": work.editions.get().id})
        self.assertFalse(work.editions.exists())
        book = Work.objects.create(kind=Kind.BOOK, title="Dune")
        self.client.post(reverse("ml_facets", args=[book.id]), {"category": "Fiction"})
        self.assertEqual(BookDetail.objects.get(work=book).category, "Fiction")
        browse = reverse("ml_browse") + "?kind=book&category="
        self.assertContains(self.client.get(browse + "Fiction"), "Dune")
        self.assertNotContains(self.client.get(browse + "Poetry"), "Dune")

    def test_gallery(self):
        """The gallery previews a theme without saving it."""
        response = self.client.get(reverse("ml_components") + "?theme=letterboxd")
        self.assertContains(response, 'data-theme="letterboxd"')
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.theme, "letterboxd")

    def test_work_page_has_history(self):
        """A tracked film's work page lists its tracker history."""
        self.client.get(reverse("ml_bulk"))
        work = Work.objects.filter(item=self.movie.item).first()
        work = work or Work.objects.create(
            kind=Kind.MOVIE, title="Heat", item=self.movie.item
        )
        self.assertContains(
            self.client.get(reverse("ml_work", args=[work.id])), "History"
        )
