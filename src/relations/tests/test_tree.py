"""Franchises nest to any depth: Marvel, the MCU, Spider-Man, then films."""

from django.contrib.auth import get_user_model
from django.test import TestCase

from catalog.models import Kind, Work
from relations.models import Franchise, FranchiseMembership


class TreeTests(TestCase):
    """The tree page, moving nodes and cycle protection."""

    def setUp(self):
        """Marvel > MCU > Spider-Man (Holland); Marvel > Spider-Man (Maguire)."""
        self.user = get_user_model().objects.create_user("u", password="x")  # noqa: S106
        self.client.force_login(self.user)
        self.marvel = Franchise.objects.create(name="Marvel")
        self.mcu = Franchise.objects.create(
            name="Marvel Cinematic Universe", parent=self.marvel
        )
        self.holland = Franchise.objects.create(
            name="Spider-Man (Holland)", parent=self.mcu, kind="series"
        )
        self.maguire = Franchise.objects.create(
            name="Spider-Man (Maguire)", parent=self.marvel, kind="series"
        )
        for node, title in (
            (self.holland, "Homecoming"),
            (self.maguire, "Spider-Man 2"),
        ):
            work = Work.objects.create(kind=Kind.MOVIE, title=title)
            FranchiseMembership.objects.create(franchise=node, work=work)

    def test_page_shows_every_level_and_rolls_up(self):
        """Marvel shows both branches; the MCU does not show the Maguire films."""
        page = self.client.get(f"/ml/franchise/{self.marvel.id}/").content.decode()
        for text in ("Marvel Cinematic Universe", "Homecoming", "Spider-Man 2"):
            self.assertIn(text, page)
        self.assertIn("0 of 2 done", page)
        mcu = self.client.get(f"/ml/franchise/{self.mcu.id}/").content.decode()
        self.assertIn("Homecoming", mcu)
        self.assertNotIn("Spider-Man 2", mcu)

    def test_list_shows_roots_only(self):
        """Only the top of each tree is a card."""
        page = self.client.get("/ml/franchises/").content.decode()
        self.assertIn("Marvel", page)
        self.assertNotIn("Spider-Man (Holland)", page)

    def test_move_and_no_cycles(self):
        """A node can move; moving Marvel under the MCU is refused."""
        self.client.post(
            f"/ml/franchise/{self.maguire.id}/parent", {"parent": self.mcu.id}
        )
        self.maguire.refresh_from_db()
        self.assertEqual(self.maguire.parent, self.mcu)
        self.client.post(
            f"/ml/franchise/{self.marvel.id}/parent", {"parent": self.mcu.id}
        )
        self.marvel.refresh_from_db()
        self.assertIsNone(self.marvel.parent)

    def test_add_child(self):
        """A sub-franchise is created under the page's node."""
        self.client.post(f"/ml/franchise/{self.marvel.id}/child", {"name": "X-Men"})
        self.assertTrue(Franchise.objects.filter(name="X-Men", parent=self.marvel))
