from django.contrib.auth import get_user_model
from django.test import TestCase

from app.mixins import disable_fetch_releases
from app.models import Game, Item
from catalog.models import Kind, Work
from ownership import reshelf
from ownership.models import Entitlement


class ReshelfTests(TestCase):
    """Owned, never-started Planning games move out of Planning."""

    def setUp(self):
        """One owned unstarted game, one owned started, one not owned."""
        self.user = get_user_model().objects.create_user("r", password="p")  # noqa: S106
        with disable_fetch_releases():
            for n, (progress, owned) in enumerate([(0, True), (5, True), (0, False)]):
                item = Item.objects.create(
                    media_id=str(n),
                    source="manual",
                    media_type="game",
                    title=f"G{n}",
                    image="none",
                )
                Game.objects.create(
                    item=item, user=self.user, status="Planning", progress=progress
                )
                if owned:
                    work = Work.objects.create(kind=Kind.GAME, title=f"G{n}", item=item)
                    Entitlement.objects.create(
                        user=self.user, work=work, store="steam", kind="purchase"
                    )

    def test_only_owned_unstarted_games_move(self):
        """One game moves; started and unowned ones stay in Planning."""
        self.assertEqual(reshelf.candidates(self.user).count(), 1)
        self.assertEqual(reshelf.reshelf(self.user, "Owned"), 1)
        statuses = sorted(Game.objects.values_list("status", flat=True))
        self.assertEqual(statuses, ["Owned", "Planning", "Planning"])

    def test_bad_target_is_refused(self):
        """Only Backlog and Owned are allowed targets."""
        with self.assertRaises(ValueError):
            reshelf.reshelf(self.user, "Completed")
