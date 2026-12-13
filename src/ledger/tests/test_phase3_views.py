from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ownership.models import Entitlement, Possession


class Phase3ViewTests(TestCase):
    """Import page, physical copies and duplicates page."""

    def setUp(self):
        """Log in."""
        self.user = get_user_model().objects.create_user("v", password="p")  # noqa: S106
        self.client.login(username="v", password="p")  # noqa: S106

    def test_import_page_and_upload(self):
        """A CSV upload records ownership; a bad one reports and changes nothing."""
        url = reverse("ml_import_library")
        self.assertEqual(self.client.get(url).status_code, 200)
        good = SimpleUploadedFile("a.csv", b"store,title\ngog,Hades\n")
        self.client.post(url, {"format": "csv", "file": good})
        self.assertEqual(Entitlement.objects.count(), 1)
        bad = SimpleUploadedFile("b.csv", b"store,title,kind\ngog,X,nope\n")
        self.client.post(url, {"format": "csv", "file": bad})
        self.assertEqual(Entitlement.objects.count(), 1)

    def test_possession_form(self):
        """A physical copy is saved; a missing form is rejected."""
        work = Work.objects.create(kind=Kind.GAME, title="Zelda")
        url = reverse("ml_add_possession", args=[work.id])
        self.client.post(url, {"form": "cartridge", "price": "30", "currency": "eur"})
        self.client.post(url, {"form": ""})
        self.client.post(url, {"form": "disc", "price": "abc"})
        copy = Possession.objects.get()
        self.assertEqual((copy.form, copy.currency), ("cartridge", "EUR"))
        self.assertContains(
            self.client.get(reverse("ml_work", args=[work.id])), "cartridge"
        )

    def test_duplicates_page_and_merge(self):
        """The page lists a pair and merging removes one."""
        a = Work.objects.create(kind=Kind.GAME, title="Hades")
        b = Work.objects.create(kind=Kind.GAME, title="hades")
        self.assertContains(
            self.client.get(reverse("ml_duplicates")), "Possible duplicates"
        )
        self.client.post(reverse("ml_merge"), {"target": a.id, "work": [a.id, b.id]})
        self.assertEqual(Work.objects.count(), 1)
        self.client.post(reverse("ml_merge"), {"work": [a.id]})
        self.assertEqual(Work.objects.count(), 1)
