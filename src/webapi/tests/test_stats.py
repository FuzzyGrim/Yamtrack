"""Stats, summary, first activity and listen activity."""

from listens.models import Track
from webapi.tests.support import BASE, WebApiCase, add_listen


class StatsTests(WebApiCase):
    """Headline numbers for Ana only."""

    def test_stats_keys_and_counts(self):
        """Stats carry the documented keys and Ana's counts."""
        body = self.client.get(BASE + "stats", **self.read).json()
        for key in (
            "listen_count",
            "track_count",
            "album_count",
            "artist_count",
            "minutes_listened",
            "days_active",
            "longest_streak",
            "avg_daily_plays",
            "tracks_per_artist",
            "albums_per_artist",
        ):
            self.assertIn(key, body)
        self.assertEqual(body["listen_count"], 1)
        self.assertEqual(body["artist_count"], 1)

    def test_summary_top_lists(self):
        """Summary carries totals and ranked top lists."""
        add_listen(self.ana, artist="Ana Artist", track="Ana Song", hours_ago=2)
        body = self.client.get(BASE + "summary", **self.read).json()
        self.assertEqual(body["plays"], 2)
        self.assertEqual(body["new_artists"], 1)
        self.assertEqual(body["top_artists"][0]["rank"], 1)
        self.assertEqual(body["top_artists"][0]["item"]["listen_count"], 2)
        self.assertLessEqual(len(body["top_tracks"]), 5)

    def test_first_activity_time(self):
        """First activity is the earliest listen, as RFC 3339 text."""
        body = self.client.get(BASE + "first-activity", **self.read).json()
        self.assertIsInstance(body["time"], str)

    def test_first_activity_epoch_without_listens(self):
        """A user with no listens gets the unix epoch."""
        from users.models import User  # noqa: PLC0415
        from webapi.tests.support import bearer  # noqa: PLC0415

        empty = User.objects.create_user(username="cy", password="pw-test-123")  # noqa: S106
        body = self.client.get(
            BASE + "first-activity", **bearer(empty, ["listens:read"])
        ).json()
        self.assertEqual(body["time"], "1970-01-01T00:00:00Z")

    def test_listen_activity_shape_and_streak(self):
        """Activity lists buckets and a streak that includes today."""
        body = self.client.get(BASE + "listen-activity?step=day", **self.read).json()
        self.assertEqual(len(body["activity"]), 12)
        self.assertEqual(sum(item["listens"] for item in body["activity"]), 1)
        self.assertEqual(body["streak"], 1)
        self.assertIn("T00:00:00", body["activity"][-1]["start_time"])

    def test_listen_activity_isolated(self):
        """Ben's listens do not change Ana's activity."""
        body = self.client.get(BASE + "listen-activity?step=year", **self.read).json()
        self.assertEqual(sum(item["listens"] for item in body["activity"]), 1)

    def test_listen_activity_steps_and_filter(self):
        """Every step buckets; a foreign id filter counts nothing."""
        theirs = Track.objects.get(user=self.ben)
        for step in ("week", "month"):
            url = BASE + f"listen-activity?step={step}&range=3"
            body = self.client.get(url, **self.read).json()
            self.assertEqual(len(body["activity"]), 3)
        url = BASE + f"listen-activity?track_id={theirs.id}"
        body = self.client.get(url, **self.read).json()
        self.assertEqual(sum(item["listens"] for item in body["activity"]), 0)
        self.assertEqual(body["streak"], 0)
