"""Select mode, inline cells, tags, saved views, backdrop and page budgets."""

from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Sources, Status
from app.providers.tmdb import get_backdrop_url
from catalog.models import Kind, Work
from ledger.models import Opinion, Plan, SavedView
from users.models import User


class ListToolsTests(TestCase):
    """Everything done from the list and work pages."""

    def setUp(self):
        """Track two films."""
        self.user = User.objects.create_user(
            username="joy",
            password="x",  # noqa: S106
            profile_private=False,
        )
        self.client.force_login(self.user)
        self.items = [self.track(n) for n in range(2)]
        self.list_url = reverse("medialist", args=["joy", MediaTypes.MOVIE.value])

    def track(self, n):
        """Track a film by hand."""
        item = Item.objects.create(
            media_id=str(n),
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title=f"Film {n:03}",
            image="http://img.test/x.jpg",
        )
        Movie.objects.create(item=item, user=self.user, status=Status.PLANNING.value)
        return item

    def bulk(self, **data):
        """Preview a change from select mode and return the plan."""
        self.client.post(reverse("ml_bulk"), {"source": "list", **data})
        return Plan.objects.order_by("-pk").first()

    def run_plan(self, plan, action):
        """Apply or undo a plan."""
        self.client.post(reverse("ml_bulk_run", args=[plan.pk, action]))

    def test_own_list_has_select_and_cells_in_both_layouts(self):
        """Grid and List offer select mode to the owner only."""
        for layout in ("grid", "table"):
            page = self.client.get(self.list_url, {"layout": layout})
            self.assertContains(page, 'class="ml-pick"')
        self.assertContains(page, reverse("ml_cell"))
        self.client.logout()
        page = self.client.get(self.list_url, {"layout": "table"})
        self.assertNotContains(page, 'class="ml-pick"')
        self.assertNotContains(page, reverse("ml_cell"))

    def test_bulk_status_from_selection(self):
        """Only the ticked films change."""
        plan = self.bulk(item=[self.items[0].pk], set_status=Status.DROPPED.value)
        self.run_plan(plan, "apply")
        statuses = dict(Movie.objects.values_list("item_id", "status"))
        self.assertEqual(statuses[self.items[0].pk], Status.DROPPED.value)
        self.assertEqual(statuses[self.items[1].pk], Status.PLANNING.value)

    def test_nothing_ticked_is_not_everything(self):
        """An empty selection makes no plan."""
        self.assertIsNone(self.bulk(set_status=Status.DROPPED.value))

    def test_tag_apply_and_undo(self):
        """A tag is added and taken back."""
        plan = self.bulk(item=[self.items[0].pk], set_tag="comfort")
        self.run_plan(plan, "apply")
        self.assertEqual(Opinion.objects.get().tags, ["comfort"])
        self.run_plan(plan, "undo")
        self.assertEqual(Opinion.objects.get().tags, [])

    def test_inline_cell(self):
        """A cell edit saves through a plan that can be undone."""
        url = reverse("ml_cell")
        item = self.items[0].pk
        response = self.client.post(
            url, {"item": item, "field": "rating", "value": "4.0"}
        )
        self.assertEqual(response.status_code, 204)
        self.assertIn("ml:saved", response["HX-Trigger"])
        self.assertEqual(Movie.objects.get(item_id=item).score, 8)
        self.assertEqual(Plan.objects.get().state, Plan.State.APPLIED)
        for field, value in (("rating", "11"), ("visibility", "public")):
            bad = self.client.post(url, {"item": item, "field": field, "value": value})
            self.assertEqual(bad.status_code, 400)

    def test_cell_cannot_touch_another_user(self):
        """Somebody else's film is not changed."""
        other = User.objects.create_user(username="ann", password="x")  # noqa: S106
        self.client.force_login(other)
        self.client.post(
            reverse("ml_cell"),
            {"item": self.items[0].pk, "field": "status", "value": "Dropped"},
        )
        self.assertFalse(Movie.objects.filter(status="Dropped").exists())

    def test_tags_on_the_work_page(self):
        """Tags are trimmed and not repeated."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        self.client.post(
            reverse("ml_rate", args=[work.pk]), {"tags": " a, b ,a,", "review": ""}
        )
        self.assertEqual(Opinion.objects.get(work=work).tags, ["a", "b"])

    def test_saved_view(self):
        """A view is stored as a local address, listed and deleted."""
        response = self.client.post(
            reverse("ml_view_save"),
            {
                "media_type": MediaTypes.MOVIE.value,
                "name": "Unseen",
                "status": Status.PLANNING.value,
                "layout": "grid",
            },
        )
        view = SavedView.objects.get()
        self.assertTrue(view.url.startswith(self.list_url + "?"))
        self.assertRedirects(response, view.url, fetch_redirect_response=False)
        self.assertContains(self.client.get(self.list_url), "Unseen")
        self.client.post(reverse("ml_view_delete", args=[view.pk]))
        self.assertFalse(SavedView.objects.exists())

    def test_backdrop(self):
        """A work with a picture gets a backdrop."""
        work = Work.objects.create(
            kind=Kind.MOVIE, title="Heat", image="http://img.test/x.jpg"
        )
        page = self.client.get(reverse("ml_work", args=[work.pk]))
        self.assertContains(page, "ml-work-backdrop")
        self.assertEqual(get_backdrop_url(None), "")
        self.assertTrue(get_backdrop_url("/a.jpg").endswith("/w1280/a.jpg"))

    def test_first_paint_budget(self):
        """The first page stays the same size however long the list is."""
        for n in range(2, 40):
            self.track(n)
        small = self.client.get(self.list_url, {"layout": "grid"})
        for n in range(40, 80):
            self.track(n)
        big = self.client.get(self.list_url, {"layout": "grid"})
        self.assertEqual(len(big.context["media_list"]), 32)
        self.assertLess(len(big.content), len(small.content) * 1.05)
        self.assertContains(big, "data-src=")
        self.assertContains(big, 'hx-trigger="revealed', count=1)
