"""Saving an entry today is not the same as watching it today."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from app import activity
from app.models import TV, Episode, Item, MediaTypes, Season, Sources, Status
from app.tracking import note_today


class WatchedTodayTests(TestCase):
    """Only a ticked box or a typed date puts today on an entry."""

    def test_form_answer(self):
        """Ticked, unticked and not asked are three different answers."""
        row = Season()
        note_today(row, {})
        self.assertFalse(hasattr(row, "watched_today"))
        note_today(row, {"ask_today": "1"})
        self.assertFalse(row.watched_today)
        note_today(row, {"ask_today": "1", "watched_today": "1"})
        self.assertTrue(row.watched_today)

    def test_completed_without_a_date_is_not_activity(self):
        """A status change with no date stays out of recent activity."""
        now = timezone.now()
        entry = {"media_type": "tv", "date": now, "changes": []}
        change = {"field": "status", "old": "Planning", "new": Status.COMPLETED.value}
        entry["changes"] = [change]
        self.assertFalse(activity._consumed(entry, change))
        entry["changes"] = [change, {"field": "end_date", "new": now}]
        self.assertTrue(activity._consumed(entry, change))

    def test_unticked_completion_leaves_episodes_undated(self):
        """Marking a season complete stamps no date unless asked."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.SEASON.value,
            title="S",
            season_number=1,
            image="x",
        )
        episode = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.EPISODE.value,
            title="S",
            season_number=1,
            episode_number=1,
            image="x",
        )
        tv_item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.TV.value,
            title="S",
            image="x",
        )
        tv = TV.objects.bulk_create([TV(item=tv_item, user=user)])[0]
        season = Season.objects.bulk_create(
            [Season(item=item, user=user, related_tv=tv)]
        )[0]
        season.watched_today = False
        season.get_episode_item = lambda *_args: episode

        rows = season.get_remaining_eps(
            {"episodes": [{"episode_number": 1, "air_date": "2020-01-01"}]},
            current_date=timezone.localdate(),
        )

        self.assertEqual([r.end_date for r in rows], [None])
        self.assertIsInstance(rows[0], Episode)
