"""One work page layout and the facet declaration."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import ComicDetail, Kind, Work


class WorkPageTests(TestCase):
    """Both work pages show the same parts in the same order."""

    def setUp(self):
        """Log in and track a movie that the catalog knows."""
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
            Movie.objects.create(
                item=item,
                user=self.user,
                status=Status.COMPLETED.value,
                notes="my own words",
            )
        self.work = Work.objects.filter(item=item).first() or Work.objects.create(
            kind=Kind.MOVIE, title="Heat", item=item
        )

    def assert_order(self, page, *marks):
        """Each mark is present, in this order."""
        spots = [page.find(mark) for mark in marks]
        self.assertNotIn(-1, spots, marks)
        self.assertEqual(spots, sorted(spots), marks)

    def test_work_page_order(self):
        """Actions, standing, availability, your words, history."""
        page = self.client.get(reverse("ml_work", args=[self.work.id])).content.decode()
        self.assert_order(
            page,
            'id="actions"',
            'id="where"',
            'id="physical"',
            'id="review"',
            'id="links"',
            'id="log"',
            'id="details"',
        )

    @patch("app.providers.services.get_media_metadata")
    def test_provider_page(self, meta):
        """The provider page has the same action bar, standing line and words."""
        meta.return_value = {
            "media_id": "949",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.MOVIE.value,
            "title": "Heat",
            "image": "http://example.com/a.jpg",
            "max_progress": 1,
        }
        url = reverse(
            "media_details",
            kwargs={
                "source": "tmdb",
                "media_type": "movie",
                "media_id": "949",
                "title": "heat",
            },
        )
        page = self.client.get(url).content.decode()
        self.assert_order(
            page,
            "Completed",
            'id="actions"',
            'id="where"',
            "my own words",
            "Add a comment",
        )


class FacetTests(TestCase):
    """The declaration drives the sidebar and the list filters."""

    def test_comic_facet(self):
        """A declared facet filters the list and has sidebar sub-entries."""
        user = get_user_model().objects.create_user("u", password="x")  # noqa: S106
        self.client.force_login(user)
        url = reverse("medialist", args=["u", "comic"])
        with patch("app.providers.services.get_media_metadata") as meta:
            meta.return_value = {"max_progress": None}
            for title, origin in (("Nana", "manga"), ("Tintin", "bd")):
                item = Item.objects.create(
                    media_id=title,
                    source=Sources.MANUAL.value,
                    media_type=MediaTypes.COMIC.value,
                    title=title,
                    image="http://example.com/a.jpg",
                )
                user.comic_set.create(item=item, status=Status.PLANNING.value)
                work = Work.objects.filter(item=item).first() or Work.objects.create(
                    kind=Kind.COMIC, title=title, item=item
                )
                ComicDetail.objects.update_or_create(
                    work=work, defaults={"origin": origin}
                )
        page = self.client.get(url, {"origin": "bd", "layout": "grid"})
        self.assertEqual([m.item.title for m in page.context["media_list"]], ["Tintin"])
        self.assertContains(page, reverse("ml_visual", args=["manga"]))
        self.assertContains(page, "&amp;origin=bd&layout=table")
