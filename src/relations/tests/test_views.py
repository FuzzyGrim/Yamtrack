"""Relation editing, review queue, franchise page, facets, soundtrack."""

from datetime import UTC, date, datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ledger.models import Progress
from listens.ingest import record
from relations.models import Franchise, FranchiseMembership, Relation


class RelationViewTests(TestCase):
    """The Phase 5 pages and forms."""

    def setUp(self):
        """Log in and make a game and a film."""
        self.user = get_user_model().objects.create_user("r", password="p")  # noqa: S106
        self.client.login(username="r", password="p")  # noqa: S106
        self.game = Work.objects.create(
            kind=Kind.GAME,
            title="Cyberpunk 2077",
            first_release_date=date(2020, 12, 10),
        )
        self.show = Work.objects.create(
            kind=Kind.SHOW, title="Edgerunners", first_release_date=date(2022, 9, 13)
        )

    def test_link_and_review_queue(self):
        """A manual link is accepted; a harvested one waits for a decision."""
        self.client.post(
            reverse("ml_relate", args=[self.game.id]),
            {"to_title": "edgerunners", "type": "adaptation"},
        )
        self.assertEqual(Relation.objects.get().status, "accepted")
        harvested = Relation.objects.create(
            from_work=self.show, to_work=self.game, type="prequel", status="harvested"
        )
        self.assertContains(self.client.get(reverse("ml_review")), "prequel".title())
        self.client.post(
            reverse("ml_decide", args=[harvested.id]), {"verdict": "rejected"}
        )
        harvested.refresh_from_db()
        self.assertEqual(harvested.status, "rejected")

    def test_decide_never_redirects_off_site(self):
        """A foreign next address falls back to the review queue."""
        rel = Relation.objects.create(
            from_work=self.show, to_work=self.game, type="prequel", status="harvested"
        )
        response = self.client.post(
            reverse("ml_decide", args=[rel.id]),
            {"verdict": "accepted", "next": "https://evil.example/x"},
        )
        self.assertEqual(response.url, reverse("ml_review"))

    def test_franchise_page_orders_and_rolls_up(self):
        """Members group by kind, list in release order, show your progress."""
        self.client.post(
            reverse("ml_join_franchise", args=[self.show.id]), {"name": "Cyberpunk"}
        )
        self.client.post(
            reverse("ml_join_franchise", args=[self.game.id]), {"name": "cyberpunk"}
        )
        node = Franchise.objects.get()
        self.assertEqual(FranchiseMembership.objects.count(), 2)
        Progress.objects.create(user=self.user, work=self.game, status="Completed")
        page = self.client.get(reverse("ml_franchise", args=[node.id]))
        self.assertContains(page, "Game 1/1")
        body = page.content.decode()
        self.assertLess(
            body.index("Cyberpunk 2077", body.index("Release order")),
            body.index("Edgerunners", body.index("Release order")),
        )

    def test_facets_and_browse(self):
        """Comic facets save and filter the browse page."""
        comic = Work.objects.create(kind=Kind.COMIC, title="Berserk")
        Work.objects.create(kind=Kind.COMIC, title="Nana")
        self.client.post(
            reverse("ml_facets", args=[comic.id]),
            {"origin": "manga", "demographic": "seinen", "colour": "no"},
        )
        got = self.client.get(
            reverse("ml_browse"), {"kind": "comic", "demographic": "seinen"}
        )
        self.assertContains(got, "Berserk")
        self.assertNotContains(got, "Nana")
        self.assertContains(
            self.client.get(reverse("ml_work", args=[comic.id])), "Comic facets"
        )

    def test_soundtrack_counts_listens(self):
        """A linked soundtrack shows how often you played its album."""
        self.client.post(
            reverse("ml_soundtrack", args=[self.game.id]),
            {"album": "Phantom Liberty OST"},
        )
        user = self.user
        record(
            user,
            "t",
            "1",
            date_time(1),
            artist="X",
            track="A",
            release="Phantom Liberty OST",
        )
        page = self.client.get(reverse("ml_work", args=[self.game.id]))
        self.assertContains(page, "Phantom Liberty OST")
        self.assertContains(page, "1 listen")


def date_time(day):
    """Return an aware datetime in December 2026."""
    return datetime(2026, 12, day, tzinfo=UTC)
