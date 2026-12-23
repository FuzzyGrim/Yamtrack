from django.contrib.auth import get_user_model
from django.test import TestCase

from app import public
from app.models import Item, MediaTypes, Movie, Status
from catalog.models import Work
from ownership.models import Entitlement


def _user(name):
    user = get_user_model().objects.create_user(username=name, password="p")  # noqa: S106
    user.profile_private = False
    user.save(update_fields=["profile_private"])
    return user


def _holding(user, title, store, kind="game"):
    work = Work.objects.create(kind=kind, title=title)
    return Entitlement.objects.create(
        user=user, work=work, store=store, kind="purchase"
    )


class PublicLibraryTests(TestCase):
    """Visitors can search, filter and page the library; copies collapse per title."""

    def setUp(self):
        """Five holdings: two copies in Steam, one in GOG, one other game, one film."""
        self.owner = _user("lib")
        _holding(self.owner, "Dark Souls", "steam")
        _holding(self.owner, "Dark Souls", "steam")  # duplicate copy, same store
        _holding(self.owner, "Dark Souls", "gog")
        _holding(self.owner, "Hollow Knight", "steam")
        _holding(self.owner, "Dune", "steam", kind="movie")

    def _grid(self, query=""):
        response = self.client.get(f"/u/lib/library{query}")
        self.assertEqual(response.status_code, 200)
        return [e.work.title for e in response.context["rows"]]

    def test_copies_collapse_to_one_tile_with_its_stores(self):
        """Every copy of a title, in any store, is one tile that names the stores."""
        self.assertEqual(self._grid(), ["Dark Souls", "Dune", "Hollow Knight"])
        response = self.client.get("/u/lib/library")
        self.assertEqual(response.context["rows"][0].stores, "gog, steam")
        for store in ("gog", "steam"):
            self.assertContains(response, f'<span class="ml-os">{store}</span>')

    def test_owner_hide_covers_every_copy(self):
        """Hiding a tile hides the copies in all stores."""
        self.client.force_login(self.owner)
        first = Entitlement.objects.filter(user=self.owner).first()
        self.client.post(f"/ml/library/hide/{first.pk}")
        self.client.logout()
        self.assertEqual(self._grid(), ["Dune", "Hollow Knight"])

    def test_search_filters_the_grid(self):
        """The search box narrows the grid by title."""
        self.assertEqual(self._grid("?q=souls"), ["Dark Souls"])

    def test_kind_filters_the_grid(self):
        """The kind dropdown narrows the grid."""
        self.assertEqual(self._grid("?kind=movie"), ["Dune"])

    def test_search_and_store_combine(self):
        """Search and store chip together."""
        self.assertEqual(self._grid("?q=dark&store=gog"), ["Dark Souls"])

    def test_pages_split_the_grid(self):
        """Long libraries are split into pages."""
        original = public.LIBRARY_PAGE
        public.LIBRARY_PAGE = 2
        try:
            response = self.client.get("/u/lib/library?page=2")
        finally:
            public.LIBRARY_PAGE = original
        self.assertEqual(response.context["page"].number, 2)
        self.assertEqual(len(response.context["rows"]), 1)


class PublicTitleHistoryTests(TestCase):
    """A title shows every run, not only the newest."""

    def test_rewatches_are_all_listed(self):
        """Every run of a title is kept for the title page."""
        owner = _user("hist")
        item = Item.objects.create(
            media_id="9",
            source="manual",
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="https://example.com/a.jpg",
        )
        Movie.objects.create(item=item, user=owner, status=Status.COMPLETED.value)
        Movie.objects.create(item=item, user=owner, status=Status.IN_PROGRESS.value)
        response = self.client.get(f"/hist/title/{item.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["entries"]), 2)
