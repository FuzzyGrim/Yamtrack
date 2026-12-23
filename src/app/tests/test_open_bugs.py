"""Reported bugs: typed rating scale, artist splitting, feedback, add-ons."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import Game, Item, MediaTypes, Sources, Status
from catalog.models import Kind, Work
from ledger.models import Opinion
from listens import stats
from listens.models import Artist, Listen, Take
from relations.models import Relation


class OpenBugs(TestCase):
    """One check per reported bug."""

    def setUp(self):
        """Log in a user on the default 5 star scale."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)

    def test_take_rating_is_typed_on_the_chosen_scale(self):
        """4 stars is stored as 8, and saving it again changes nothing."""
        self.user.rating_scale = "5"
        self.user.save()
        artist = Artist.objects.create(user=self.user, key="a", name="A")
        url = reverse("ml_take", args=["u", "artist", artist.pk])
        for _ in range(2):
            self.client.post(url, {"rating": "4"})
            self.assertEqual(Take.objects.get().rating, Decimal("8.0"))

    def test_work_rating_is_typed_on_the_chosen_scale(self):
        """8 out of 10 is stored as 4 out of 5."""
        self.user.rating_scale = "10"
        self.user.save()
        work = Work.objects.create(kind=Kind.BOOK, title="B")
        self.client.post(reverse("ml_rate", args=[work.pk]), {"rating": "8"})
        self.assertEqual(Opinion.objects.get().rating, Decimal("4.0"))
        self.assertContains(
            self.client.get(reverse("ml_work", args=[work.pk])), 'value="8.0"'
        )

    def test_joined_credit_counts_each_artist(self):
        """A two artist credit is two artists."""
        Listen.objects.create(
            user=self.user,
            artist="QARAN ; Badshah",
            track="t",
            name_key="t",
            listened_at=timezone.now(),
        )
        summary = stats.summary(self.user)
        self.assertEqual(summary["artists"], 2)
        self.assertEqual(
            [row["artist"] for row in summary["top_artists"]], ["Badshah", "QARAN"]
        )

    def test_hiding_a_game_confirms(self):
        """The card button swaps nothing, so it must send a toast."""
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.GAME.value,
            title="G",
            image="http://example.com/x.jpg",
        )
        Game.objects.create(item=item, user=self.user, status=Status.PAUSED.value)
        response = self.client.post(reverse("game_hide", args=[item.pk]))
        self.assertIn("ml:saved", response["HX-Trigger"])

    def test_store_import_links_add_ons(self):
        """An imported soundtrack hangs under its game."""
        upload = SimpleUploadedFile(
            "g.csv", b"store,title\ngog,Hades\ngog,Hades - Soundtrack\n"
        )
        self.client.post(
            reverse("ml_import_library"), {"format": "csv", "file": upload}
        )
        self.assertEqual(Relation.objects.get().type, Relation.Type.ADDON)
