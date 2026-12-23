"""Listen history and now-playing: paging, clamp, time filters, isolation."""

from datetime import UTC, datetime

from django.test import Client
from django.utils import timezone

from listens.models import Artist, Listen, NowPlaying, Track
from webapi.serializers import parse_image_uuid
from webapi.tests.support import BASE, WebApiCase, add_listen


class ListensTests(WebApiCase):
    """GET listens and GET now-playing for one user at a time."""

    def test_listens_shape(self):
        """Items carry time and a Koito-style track."""
        body = self.client.get(BASE + "listens", **self.read).json()
        self.assertEqual(body["current_page"], 1)
        self.assertEqual(body["items_per_page"], 100)
        self.assertEqual(body["total_record_count"], 1)
        self.assertFalse(body["has_next_page"])
        item = body["items"][0]
        self.assertEqual(item["track"]["title"], "Ana Song")
        self.assertEqual(
            item["track"]["artists"],
            [{"id": Artist.objects.get(user=self.ana).id, "name": "Ana Artist"}],
        )
        song = Track.objects.get(user=self.ana)
        self.assertEqual(item["track"]["id"], song.id)
        kind, pk = parse_image_uuid(item["track"]["image"]["xs"].split("/")[2])
        self.assertEqual((kind, pk), ("albums", song.release_id))
        self.assertTrue(item["time"].endswith("Z"))

    def test_limit_over_500_falls_back_to_100(self):
        """500 is allowed, 501 becomes the default."""
        for limit, expected in ((500, 500), (501, 100)):
            url = BASE + f"listens?limit={limit}"
            body = self.client.get(url, **self.read).json()
            self.assertEqual(body["items_per_page"], expected)

    def test_id_filters(self):
        """artist_id, album_id and track_id narrow the list; foreign ids match none."""
        add_listen(self.ana, artist="Other", track="Elsewhere", release="Album B")
        mine = Track.objects.get(user=self.ana, title="Ana Song")
        theirs = Track.objects.get(user=self.ben)
        for name, mine_id, their_id in (
            ("track_id", mine.id, theirs.id),
            ("album_id", mine.release_id, theirs.release_id),
            ("artist_id", mine.artists.get().id, theirs.artists.get().id),
        ):
            url = BASE + f"listens?{name}={mine_id}"
            body = self.client.get(url, **self.read).json()
            titles = [item["track"]["title"] for item in body["items"]]
            self.assertEqual(titles, ["Ana Song"])
            url = BASE + f"listens?{name}={their_id}"
            self.assertEqual(self.client.get(url, **self.read).json()["items"], [])

    def test_year_and_timezone_window(self):
        """A calendar year in a zone keeps only that year's listens."""
        add_listen(self.ana, track="Old", hours_ago=24 * 800)
        year = timezone.now().year - 2
        old = Listen.objects.get(user=self.ana, track="Old")
        old.listened_at = datetime(year, 6, 1, tzinfo=UTC)
        old.save()
        url = BASE + f"listens?year={year}&tz=Europe/Budapest"
        body = self.client.get(url, **self.read).json()
        self.assertEqual([i["track"]["title"] for i in body["items"]], ["Old"])

    def test_junk_parameters_are_400(self):
        """Out of range numbers are refused, not crashed on."""
        for query in ("month=13", "artist_id=x", "from=" + "9" * 30, "period=decade"):
            response = self.client.get(BASE + "listens?" + query, **self.read)
            self.assertEqual(response.status_code, 400, query)

    def test_page_below_one_becomes_one(self):
        """Page 0 or a junk page is served as page 1."""
        body = self.client.get(BASE + "listens?page=0", **self.read).json()
        self.assertEqual(body["current_page"], 1)

    def test_paging_slices_results(self):
        """Page 2 of limit 2 skips the first two listens."""
        for n in range(3):
            add_listen(self.ana, track=f"Extra {n}", hours_ago=n + 2)
        body = self.client.get(BASE + "listens?limit=2&page=2", **self.read).json()
        self.assertEqual(body["total_record_count"], 4)
        self.assertFalse(body["has_next_page"])
        self.assertEqual(len(body["items"]), 2)

    def test_from_to_filters_by_unix_seconds(self):
        """A from bound after every listen gives an empty page."""
        later = int(datetime(2100, 1, 1, tzinfo=UTC).timestamp())
        body = self.client.get(BASE + f"listens?from={later}", **self.read).json()
        self.assertEqual(body["items"], [])

    def test_bad_from_is_400(self):
        """A from that is not a number is a 400."""
        response = self.client.get(BASE + "listens?from=yesterday", **self.read)
        self.assertEqual(response.status_code, 400)

    def test_isolation_other_user_never_seen(self):
        """Ben's listens never appear in Ana's response."""
        body = self.client.get(BASE + "listens", **self.read).json()
        titles = [item["track"]["title"] for item in body["items"]]
        self.assertNotIn("Ben Song", titles)

    def test_now_playing_idle_and_active(self):
        """No playback gives currently_playing false; a live row gives the track."""
        playing = {"HTTP_AUTHORIZATION": self.read["HTTP_AUTHORIZATION"]}
        idle = self.client.get(BASE + "now-playing", **playing).json()
        self.assertFalse(idle["currently_playing"])
        self.assertEqual((idle["started_at"], idle["track"]["id"]), (0, 0))
        NowPlaying.objects.create(
            user=self.ana,
            source="test",
            artist="Ana Artist",
            track="Ana Song",
            started_at=timezone.now(),
        )
        body = self.client.get(BASE + "now-playing", **playing).json()
        self.assertTrue(body["currently_playing"])
        self.assertEqual(body["track"]["title"], "Ana Song")
        self.assertEqual(body["track"]["id"], Track.objects.get(user=self.ana).id)
        self.assertEqual(body["track"]["listen_count"], 1)

    def test_now_playing_isolated_per_user(self):
        """Ben's playback is invisible to Ana's key."""
        NowPlaying.objects.create(
            user=self.ben,
            source="test",
            artist="Ben Artist",
            track="Ben Song",
            started_at=timezone.now(),
        )
        body = Client().get(BASE + "now-playing", **self.read).json()
        self.assertFalse(body["currently_playing"])
