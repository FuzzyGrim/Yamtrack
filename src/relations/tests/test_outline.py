"""A nested outline becomes a franchise tree with completion."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ledger.models import Progress
from relations import outline
from relations.models import Franchise

TEXT = """
# Marvel
## MCU
- Iron Man (2008)
- Thor (2011)
### Disney+ Series
- Loki (2021)
## Spider-Man
- Spider-Man (2002)
- Iron Man (2008)
"""


class OutlineTests(TestCase):
    """Headings nest, bullets are works, known works are reused."""

    def test_tree_and_completion(self):
        """Marvel holds MCU and Spider-Man; a tracked work is reused, not duplicated."""
        known = Work.objects.create(kind=Kind.MOVIE, title="Iron Man")
        nodes, works, stubs = outline.load(TEXT)
        self.assertEqual((nodes, works, stubs), (4, 5, 3))
        marvel = Franchise.objects.get(name="Marvel")
        self.assertEqual(
            sorted(c.name for c in marvel.children.all()), ["MCU", "Spider-Man"]
        )
        self.assertEqual(Work.objects.filter(title="Iron Man").count(), 1)
        self.assertEqual(
            Franchise.objects.get(name="Disney+ Series").parent.name, "MCU"
        )
        user = get_user_model().objects.create_user(username="m", password="x")  # noqa: S106
        Progress.objects.create(user=user, work=known, status="Completed")
        self.client.force_login(user)
        page = self.client.get(reverse("ml_franchise", args=[marvel.id]))
        self.assertContains(page, "1 of 4 done, 25%")
        again = outline.load(TEXT)
        self.assertEqual(again, (0, 0, 0))
