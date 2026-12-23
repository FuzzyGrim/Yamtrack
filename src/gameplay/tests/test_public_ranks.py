from django.contrib.auth import get_user_model
from django.test import TestCase

from catalog.models import Work
from gameplay.models import GameIdentity, RankSnapshot


class PublicRankTests(TestCase):
    """Visitors see multiplayer names and ranks, unless the owner switched them off."""

    def setUp(self):
        """One owned-only game with a name and two ranks."""
        self.owner = get_user_model().objects.create_user(
            username="ranks",
            password="p",  # noqa: S106
            profile_private=False,
        )
        work = Work.objects.create(kind="game", title="Valorant")
        identity = GameIdentity.objects.create(
            user=self.owner, work=work, platform="Riot", handle="joy"
        )
        for day, rank in (("2026-01-01", 3), ("2026-02-01", 7)):
            RankSnapshot.objects.create(identity=identity, taken_on=day, rank=rank)

    def test_latest_rank_is_shown(self):
        """The newest snapshot per label is what a visitor reads."""
        response = self.client.get("/u/ranks/")
        self.assertContains(response, "@joy")
        self.assertContains(response, '<span class="ml-fv-rank">7</span>', html=True)
        self.assertNotContains(response, '<span class="ml-fv-rank">3</span>', html=True)

    def test_switched_off_holdings_hide_ranks(self):
        """Turning off "What you own" takes the block away from visitors."""
        self.owner.public_off = ["holdings"]
        self.owner.save(update_fields=["public_off"])
        self.assertNotContains(self.client.get("/u/ranks/"), "ml-fv-rank")
