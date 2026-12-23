"""List cards and rows say what the owner holds, and only to the owner."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Game, Item
from catalog.models import Kind, Work
from ownership.models import Entitlement


class CardHoldings(TestCase):
    """The game list marks held entries in both layouts."""

    def setUp(self):
        """One game on the list, owned on a store."""
        self.user = get_user_model().objects.create_user("h", password="p")  # noqa: S106
        item = Item.objects.create(
            media_id="1", source="manual", media_type="game", title="G", image="x"
        )
        work = Work.objects.create(kind=Kind.GAME, title="G", item=item)
        Entitlement.objects.create(
            user=self.user, work=work, source="t", source_ref="1", store="steam"
        )
        Game.objects.bulk_create(
            [Game(item=item, user=self.user, status="Paused", progress=10)]
        )
        self.url = reverse("medialist", args=["h", "game"]) + "?os=all&layout="

    def test_owner_sees_holdings_in_grid_and_list(self):
        """Both layouts render and name the store."""
        self.client.force_login(self.user)
        for layout in ("grid", "table"):
            self.assertContains(self.client.get(self.url + layout), "Held: steam")

    def test_visitor_does_not(self):
        """Ownership is private."""
        self.user.profile_private = False
        self.user.save(update_fields=["profile_private"])
        for layout in ("grid", "table"):
            response = self.client.get(self.url + layout)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "Held:")
