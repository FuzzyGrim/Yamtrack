from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from app import overview
from app.models import Game, Item, MediaTypes, Status


class PeriodPlayTimeTests(TestCase):
    """A period counts the time played in it, not the lifetime total."""

    def test_only_the_growth_counts(self):
        """Ten hours long ago plus one this week shows one hour for the week."""
        user = get_user_model().objects.create_user(username="play")
        item = Item.objects.create(
            media_id="1",
            source="manual",
            media_type=MediaTypes.GAME.value,
            title="Game",
            image="https://example.com/a.jpg",
        )
        game = Game.objects.create(
            item=item, user=user, status=Status.IN_PROGRESS.value, progress=600
        )
        game.history.update(history_date=timezone.now() - timedelta(days=40))
        game.progress = 660
        game.save()
        self.assertEqual(
            overview.build(user, "week")["top_games"][0].period_minutes, 60
        )
        self.assertEqual(
            overview.build(user, "all")["top_games"][0].period_minutes, 660
        )

        imported = Item.objects.create(
            media_id="2",
            source="manual",
            media_type=MediaTypes.GAME.value,
            title="Imported",
            image="https://example.com/a.jpg",
        )
        other = Game.objects.create(
            item=imported, user=user, status=Status.IN_PROGRESS.value, progress=0
        )
        other.progress = 17496
        other.save()
        week = overview.build(user, "week")["top_games"]
        self.assertEqual([g.item.title for g in week], ["Game"])
