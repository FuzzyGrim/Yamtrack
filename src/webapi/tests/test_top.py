"""Top tracks, albums and artists: counts, period, clamp and isolation."""

from listens.models import Artist
from webapi.tests.support import BASE, WebApiCase, add_listen


class TopTests(WebApiCase):
    """Top lists are grouped in the database and paged."""

    def setUp(self):
        """Give Ana a repeated track so the ranking has a clear leader."""
        super().setUp()
        for _ in range(3):
            add_listen(self.ana, artist="Ana Artist", track="Ana Song", hours_ago=5)

    def test_top_tracks_counts(self):
        """The most played track comes first with its listen count."""
        body = self.client.get(BASE + "top/tracks", **self.read).json()
        self.assertEqual(body["items"][0]["item"]["title"], "Ana Song")
        self.assertEqual(body["items"][0]["item"]["listen_count"], 4)
        self.assertEqual(body["items"][0]["rank"], 1)
        self.assertEqual(body["total_record_count"], 1)

    def test_top_albums_counts(self):
        """Albums group listens by release name."""
        body = self.client.get(BASE + "top/albums", **self.read).json()
        self.assertEqual(body["items"][0]["item"]["title"], "Album A")
        self.assertEqual(body["items"][0]["item"]["listen_count"], 4)

    def test_top_artists_counts_and_isolation(self):
        """Artists count only Ana's listens."""
        body = self.client.get(BASE + "top/artists", **self.read).json()
        names = [row["item"]["name"] for row in body["items"]]
        self.assertEqual(names, ["Ana Artist"])
        self.assertEqual(body["items"][0]["item"]["listen_count"], 4)

    def test_ties_share_a_rank_and_pages_report_more(self):
        """Equal counts get the same rank across pages."""
        add_listen(self.ana, artist="B", track="B Song", release="B")
        add_listen(self.ana, artist="C", track="C Song", release="C")
        url = BASE + "top/artists?limit=2"
        first = self.client.get(url, **self.read).json()
        second = self.client.get(url + "&page=2", **self.read).json()
        self.assertTrue(first["has_next_page"])
        self.assertEqual([r["rank"] for r in first["items"]], [1, 2])
        self.assertEqual([r["rank"] for r in second["items"]], [2])

    def test_filtered_by_another_users_artist_is_empty(self):
        """A foreign artist_id shows nothing."""
        theirs = Artist.objects.get(user=self.ben)
        for kind in ("tracks", "albums"):
            url = BASE + f"top/{kind}?artist_id={theirs.id}"
            self.assertEqual(self.client.get(url, **self.read).json()["items"], [])

    def test_limit_over_500_falls_back_to_100(self):
        """A huge limit is reported back as the default."""
        body = self.client.get(BASE + "top/tracks?limit=9999", **self.read).json()
        self.assertEqual(body["items_per_page"], 100)

    def test_unknown_period_is_400(self):
        """An unknown period is rejected."""
        response = self.client.get(BASE + "top/artists?period=decade", **self.read)
        self.assertEqual(response.status_code, 400)

    def test_period_week_keeps_recent_listens(self):
        """Recent listens still count inside the week window."""
        body = self.client.get(BASE + "top/artists?period=week", **self.read).json()
        self.assertEqual(body["items"][0]["item"]["listen_count"], 4)
