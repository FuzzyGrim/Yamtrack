from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from app import overview
from app.models import Game, Item, MediaTypes, Sources, Status


class PlaySourceTests(TestCase):
    """A total that arrives from nowhere is not play."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )

    def game(self, n):
        """Game."""
        item = Item.objects.create(
            media_id=str(n),
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title=f"G{n}",
        )
        return Game.objects.create(
            item=item, user=self.user, status=Status.IN_PROGRESS.value, progress=0
        )

    def test_backfill_from_zero_is_not_play(self):
        """Backfill from zero is not play."""
        game = self.game(1)
        game.history.all().update(history_date=timezone.now() - timedelta(days=2))
        game.progress = 188
        game.save()

        self.assertEqual(overview.play_log(self.user), [])

    def test_live_tap_from_zero_is_play(self):
        """Live tap from zero is play."""
        game = self.game(2)
        game.increase_progress()

        self.assertEqual([m for _d, _p, m in overview.play_log(self.user)], [30])

    def test_import_counts_only_time_that_passed(self):
        """Import counts only time that passed."""
        game = self.game(3)
        Game.objects.filter(pk=game.pk).update(progress=600)
        game.history.all().update(progress=600)
        game.progress = 1400
        game._change_reason = "import"
        game.save()

        self.assertEqual(overview.play_log(self.user), [])

    def test_burst_of_entries_is_not_added(self):
        """Burst of entries is not added."""
        for n in range(10, 22):
            self.game(n)

        rows = overview.build(self.user, "month")["by_medium"]

        self.assertEqual(sum(r["added"] for r in rows), 0)
