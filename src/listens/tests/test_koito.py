"""Koito database import."""

import sqlite3
from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from listens import koito
from listens.importers import import_file, import_koito
from listens.ingest import record
from listens.models import Listen

SCHEMA = """
CREATE TABLE tracks (id INTEGER PRIMARY KEY, musicbrainz_id TEXT,
  release_id INTEGER, duration INTEGER);
CREATE TABLE track_aliases (track_id INTEGER, alias TEXT, source TEXT,
  is_primary INTEGER);
CREATE TABLE release_aliases (release_id INTEGER, alias TEXT, source TEXT,
  is_primary INTEGER);
CREATE TABLE artist_aliases (artist_id INTEGER, alias TEXT, source TEXT,
  is_primary INTEGER);
CREATE TABLE artist_tracks (artist_id INTEGER, track_id INTEGER, is_primary INTEGER);
CREATE TABLE listens (track_id INTEGER, listened_at INTEGER, user_id INTEGER,
  client TEXT);
INSERT INTO tracks VALUES (1, 'abc', 10, 231), (2, NULL, 10, 0);
INSERT INTO track_aliases VALUES (1, 'Tank!', 'x', 1), (1, 'Tank', 'x', 0),
  (2, 'Blue', 'x', 1);
INSERT INTO release_aliases VALUES (10, 'Cowboy Bebop', 'x', 1);
INSERT INTO artist_aliases VALUES (7, 'Yoko Kanno', 'x', 1), (8, 'Seatbelts', 'x', 1);
INSERT INTO artist_tracks VALUES (7, 1, 1), (8, 1, 0), (7, 2, 1);
INSERT INTO listens VALUES (1, 1630669528, 1, 'navidrome'), (2, 1630669900, 1, ''),
  (1, 0, 1, ''), (99, 1630670000, 1, '');
"""


def _db():
    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA)
    data = connection.serialize()
    connection.close()
    return bytes(data)


class KoitoImportTests(TestCase):
    """A Koito database becomes listens, once."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("k", password="k")  # noqa: S106

    def test_reads_names_in_primary_order(self):
        """Primary aliases win; artists are joined; bad rows are dropped."""
        rows = koito.read_bytes(_db())
        self.assertEqual(len(rows), 2)
        first = rows[0]
        self.assertEqual(first["track"], "Tank!")
        self.assertEqual(first["artist"], "Yoko Kanno, Seatbelts")
        self.assertEqual(first["release"], "Cowboy Bebop")
        self.assertEqual(first["track_ms"], 231000)
        self.assertEqual(first["mbid"], "abc")
        self.assertEqual(first["client"], "navidrome")
        self.assertIsNone(rows[1]["track_ms"])

    def test_import_is_idempotent(self):
        """Importing the same file twice adds nothing."""
        one = import_file(self.user, "koito.db", _db())
        two = import_file(self.user, "koito.db", _db())
        self.assertEqual((one["new"], two["new"]), (2, 0))
        self.assertEqual(Listen.objects.filter(user=self.user).count(), 2)

    def test_merges_with_another_source(self):
        """The same song within five seconds from another source is one listen."""
        record(
            self.user,
            "listenbrainz",
            "r1",
            datetime.fromtimestamp(1630669530, UTC),
            "Yoko Kanno, Seatbelts",
            "Tank!",
        )
        counts = import_file(self.user, "koito.db", _db())
        self.assertEqual(counts["merged"], 1)
        self.assertEqual(Listen.objects.filter(user=self.user).count(), 2)

    def test_garbage_is_a_value_error(self):
        """A SQLite file that is not Koito stops with ValueError."""
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE TABLE x (a)")
        with self.assertRaises(ValueError):
            import_file(self.user, "x.db", bytes(connection.serialize()))


class NavidromeTests(TestCase):
    """Navidrome's own scrobbles table reads like a Koito file and merges."""

    def _db(self):
        db = sqlite3.connect(":memory:")
        db.executescript(
            """
            CREATE TABLE media_file (id TEXT, mbz_recording_id TEXT, duration REAL,
              title TEXT, album TEXT, artist TEXT);
            CREATE TABLE scrobbles (id INTEGER PRIMARY KEY, media_file_id TEXT,
              user_id TEXT, submission_time INTEGER);
            INSERT INTO media_file VALUES
              ('m1', '', 200.5, 'Rockstar', 'X', 'Smokepurpp');
            INSERT INTO scrobbles (media_file_id, user_id, submission_time)
              VALUES ('m1', 'u', 1796000000);
            """
        )
        return db

    def test_reads_scrobbles_and_merges_with_other_source(self):
        """A play Koito already has merges; a new one is added."""
        user = get_user_model().objects.create_user("n", password="p")  # noqa: S106
        import_koito(
            user,
            [
                {
                    "listened_at": datetime.fromtimestamp(1796000002, UTC),
                    "artist": "Smokepurpp",
                    "track": "Rockstar",
                    "source_ref": "k:1796000002",
                }
            ],
        )
        records = list(koito.rows(self._db()))
        self.assertEqual(records[0]["source"], "navidrome")
        counts = import_koito(user, records)
        self.assertEqual(counts, {"read": 1, "new": 0, "merged": 1, "skipped": 0})
        self.assertEqual(Listen.objects.count(), 1)

    def test_statistics_and_journal_show_music(self):
        """The Statistics and Journal pages carry a Music section."""
        user = get_user_model().objects.create_user("m", password="p")  # noqa: S106
        record(
            user,
            "t",
            "1",
            datetime(2026, 12, 1, tzinfo=UTC),
            artist="Slowdive",
            track="When the Sun Hits",
        )
        self.client.login(username="m", password="p")  # noqa: S106
        for name in ("statistics", "journal"):
            page = self.client.get(
                reverse(name), {"start-date": "all", "end-date": "all"}
            )
            self.assertContains(page, "Slowdive")

    def test_manual_listen_is_added_once(self):
        """The music page form adds a listen; repeating it adds nothing."""
        user = get_user_model().objects.create_user("h", password="p")  # noqa: S106
        self.client.login(username="h", password="p")  # noqa: S106
        url = reverse("ml_add_listen", args=["h"])
        form = {
            "artist": "Aurthohin",
            "track": "Chaite Paro",
            "listened_at": "2026-12-01T10:00",
            "minutes": "4.5",
        }
        self.client.post(url, form)
        self.client.post(url, form)
        row = Listen.objects.get(user=user)
        self.assertEqual((row.track, row.track_ms), ("Chaite Paro", 270000))
        self.client.post(url, {"artist": "", "track": "x"})
        self.assertEqual(Listen.objects.count(), 1)
