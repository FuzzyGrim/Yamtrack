from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from app import overview
from app.models import Game, Item, MediaTypes, Sources, Status
from catalog.backfill import work_for_item
from gameplay.models import Run


class MarkedDayTests(TestCase):
    """A dated run entered by hand is play time on that day."""

    def test_single_day_runs_count_and_spans_do_not(self):
        """Single day runs count and spans do not."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.GAME.value,
            title="G",
            image="http://example.com/g.jpg",
        )
        game = Game.objects.create(user=user, item=item, status=Status.PLANNING.value)
        work = work_for_item(item)
        day = date(2026, 12, 1)
        Run.objects.create(user=user, work=work, started_on=day, hours=2)
        Run.objects.create(
            user=user,
            work=work,
            started_on=day,
            ended_on=date(2026, 12, 9),
            hours=30,
        )

        self.assertEqual(overview.play_log(user), [(day, game.id, 120)])
