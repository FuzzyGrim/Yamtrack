from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Kind, Work
from relations import map as tree_map
from relations.models import Franchise, FranchiseMembership, Relation


class WatchOrderTests(TestCase):
    """Watch order, your timeline and the universe map of a franchise."""

    def setUp(self):
        """Make a franchise of a film and its later prequel."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(self.user)
        self.node = Franchise.objects.create(name="Saga")
        self.first = Work.objects.create(
            kind=Kind.MOVIE, title="Film", first_release_date="2000-01-01"
        )
        self.prequel = Work.objects.create(
            kind=Kind.GAME, title="Prequel", first_release_date="2010-01-01"
        )
        for work in (self.first, self.prequel):
            FranchiseMembership.objects.create(franchise=self.node, work=work)
        Relation.objects.create(
            from_work=self.prequel, to_work=self.first, type="prequel"
        )
        self.url = reverse("ml_franchise", args=[self.node.id])

    def test_saved_story_order_wins_over_release(self):
        """Saved story order wins over release."""
        self.assertEqual(self.client.get(self.url).context["tree"]["next"], self.first)
        save = reverse("ml_franchise_order", args=[self.node.id])
        response = self.client.post(
            f"{save}?order=story", {"ids": [self.prequel.id, self.first.id]}
        )
        self.assertEqual(response.status_code, 204)

        page = self.client.get(f"{self.url}?order=story")

        self.assertEqual(page.context["tree"]["next"], self.prequel)
        self.assertEqual(self.client.post(save, {"ids": []}).status_code, 400)

    def test_timeline_and_map(self):
        """Timeline and map."""
        self.first.experiences.create(user=self.user, ended_at=timezone.now())

        page = self.client.get(self.url)

        self.assertEqual([r["work"] for r in page.context["timeline"]], [self.first])
        self.assertContains(page, "<path d=")
        self.assertEqual(len(tree_map.graph([self.first, self.prequel])["nodes"]), 2)
