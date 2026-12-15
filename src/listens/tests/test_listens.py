import json
import tempfile
from datetime import UTC, datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from listens import importers, parsers
from listens.ingest import record
from listens.models import Listen

T0 = datetime(2026, 1, 2, 12, 0, 0, tzinfo=UTC)


def lb(stamp, artist="Yoko Kanno", track="Tank!", **info):
    """Build a ListenBrainz listen."""
    return {
        "listened_at": int(stamp.timestamp()),
        "track_metadata": {
            "artist_name": artist,
            "track_name": track,
            "release_name": "Cowboy Bebop",
            "additional_info": info,
        },
    }


class IngestTests(TestCase):
    """Dedupe across sources and within one."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("l", password="p")  # noqa: S106

    def rec(self, source, ref, when, track="Tank!", **kw):
        """Record a listen."""
        return record(self.user, source, ref, when, "Yoko Kanno", track, **kw)

    def test_same_source_ref_is_stored_once(self):
        """Repeating an import adds nothing."""
        self.rec("a", "1", T0)
        _, created = self.rec("a", "1", T0)
        self.assertFalse(created)
        self.assertEqual(Listen.objects.count(), 1)

    def test_two_sources_within_window_merge(self):
        """Two sources seeing the same play make one listen with two sources."""
        a, _ = self.rec("navidrome", "n1", T0, track_ms=200000, mbid="x" * 36)
        b, created = self.rec(
            "lastfm", "l1", T0 + timedelta(seconds=3), played_ms=190000
        )
        self.assertFalse(created)
        self.assertEqual(a.pk, b.pk)
        listen = Listen.objects.get()
        self.assertEqual(listen.sources.count(), 2)
        self.assertEqual((listen.track_ms, listen.played_ms), (200000, 190000))

    def test_outside_window_is_a_new_listen(self):
        """Ten seconds apart from different sources is a repeat play."""
        self.rec("a", "1", T0)
        self.rec("b", "2", T0 + timedelta(seconds=10))
        self.assertEqual(Listen.objects.count(), 2)

    def test_repeat_from_one_source_seconds_apart_is_real(self):
        """A source reporting two plays 3 seconds apart keeps both."""
        self.rec("a", "1", T0)
        self.rec("a", "2", T0 + timedelta(seconds=3))
        self.assertEqual(Listen.objects.count(), 2)

    def test_exact_same_second_from_one_source_collapses(self):
        """Duplicate rows in one source collapse."""
        self.rec("a", "1", T0)
        self.rec("a", "2", T0)
        self.assertEqual(Listen.objects.count(), 1)

    def test_mbid_merges_and_japanese_titles_stay_apart(self):
        """The same recording id merges; different kana titles never collapse."""
        record(self.user, "a", "1", T0, "Artist", "Song (Remastered)", mbid="m" * 36)
        record(self.user, "b", "2", T0, "Artist", "Song", mbid="m" * 36)
        self.assertEqual(Listen.objects.count(), 1)
        record(self.user, "a", "3", T0, "平氏", "こんにちは")
        record(self.user, "a", "4", T0, "平氏", "さようなら")
        self.assertEqual(Listen.objects.count(), 3)


class ParserTests(TestCase):
    """Source formats."""

    def test_listenbrainz_duration_variants(self):
        """duration_ms and duration (seconds) both give track_ms."""
        a = parsers.listenbrainz(lb(T0, duration_ms=1500))
        b = parsers.listenbrainz(lb(T0, duration=2))
        self.assertEqual((a["track_ms"], b["track_ms"]), (1500, 2000))
        self.assertIsNone(parsers.listenbrainz({"track_metadata": {}}))

    def test_spotify_start_time_and_short_plays(self):
        """Start is end minus played time; under 30 s is skipped."""
        row = {
            "ts": "2026-01-02T12:04:00Z",
            "ms_played": 240000,
            "master_metadata_track_name": "T",
            "master_metadata_album_artist_name": "A",
            "spotify_track_uri": "spotify:track:1",
        }
        self.assertEqual(parsers.spotify(row)["listened_at"], T0)
        self.assertIsNone(parsers.spotify({**row, "ms_played": 5000}))
        self.assertIsNone(parsers.spotify({**row, "master_metadata_track_name": None}))

    def test_lastfm_skips_now_playing(self):
        """The nowplaying entry is skipped."""
        playing = {
            "name": "x",
            "artist": {"#text": "y"},
            "@attr": {"nowplaying": "true"},
        }
        done = {"name": "x", "artist": {"#text": "y"}, "date": {"uts": "1767355200"}}
        self.assertIsNone(parsers.lastfm(playing))
        self.assertEqual(parsers.lastfm(done)["artist"], "y")


class Reply:
    """A stand-in for a requests response."""

    def __init__(self, body):
        """Hold the JSON body."""
        self.body = body

    def raise_for_status(self):
        """Never fails."""

    def json(self):
        """Return the body."""
        return self.body


def lfm_page(total, name, uts):
    """Build one Last.fm page."""
    track = {"name": name, "artist": {"#text": "z"}, "date": {"uts": uts}}
    return {"recenttracks": {"@attr": {"totalPages": total}, "track": [track]}}


class ImportTests(TestCase):
    """File imports and Last.fm sync."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("i", password="p")  # noqa: S106

    def test_listenbrainz_file_then_lastfm_overlap(self):
        """The same plays from two sources merge."""
        rows = [lb(T0), lb(T0 + timedelta(minutes=5), track="Spokey")]
        counts = importers.import_file(self.user, "lb.json", json.dumps(rows).encode())
        self.assertEqual(counts["new"], 2)
        uts = str(int(T0.timestamp()) + 2)
        page = {
            "recenttracks": {
                "track": [
                    {
                        "name": "Tank!",
                        "artist": {"#text": "Yoko Kanno"},
                        "date": {"uts": uts},
                    }
                ]
            }
        }
        counts = importers.import_file(self.user, "r.json", json.dumps(page).encode())
        self.assertEqual((counts["new"], counts["merged"]), (0, 1))
        self.assertEqual(Listen.objects.count(), 2)

    def test_unknown_format_raises(self):
        """A file that is not a listen export is refused."""
        with self.assertRaises(ValueError):
            importers.import_file(self.user, "x.json", b'[{"hello": 1}]')

    def test_lastfm_sync_pages(self):
        """Pages are followed until totalPages."""
        calls = iter(
            [lfm_page("2", "a", "1767355200"), lfm_page("2", "b", "1767355300")]
        )
        counts = importers.sync_lastfm(
            self.user, "k", "u", get=lambda *_a, **_k: Reply(next(calls))
        )
        self.assertEqual(counts["new"], 2)

    def test_command(self):
        """The management command imports a file."""
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump([lb(T0)], f)
            f.flush()
            call_command("import_listens", "i", f.name)
        self.assertEqual(Listen.objects.count(), 1)


class ApiTests(TestCase):
    """The ListenBrainz-compatible endpoint, as Navidrome uses it."""

    def setUp(self):
        """Create a user with a token."""
        self.user = get_user_model().objects.create_user("n", password="p")  # noqa: S106
        self.auth = {"HTTP_AUTHORIZATION": f"Token {self.user.token}"}

    def post(self, body, **kw):
        """POST JSON to submit-listens."""
        return self.client.post(
            "/1/submit-listens", json.dumps(body), content_type="application/json", **kw
        )

    def test_validate_token(self):
        """Good and bad tokens, without a login session."""
        ok = self.client.get("/1/validate-token", **self.auth).json()
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["user_name"], "n")
        bad = self.client.get(
            "/1/validate-token", HTTP_AUTHORIZATION="Token nope"
        ).json()
        self.assertFalse(bad["valid"])

    def test_submit_single_playing_now_and_errors(self):
        """Singles are stored, playing_now is ignored, bad input is refused."""
        item = lb(T0, submission_client="navidrome", duration_ms=1000)
        body = {"listen_type": "single", "payload": [item]}
        self.assertEqual(self.post(body, **self.auth).status_code, 200)
        self.assertEqual(self.post(body, **self.auth).status_code, 200)  # repeat
        self.assertEqual(Listen.objects.count(), 1)
        self.assertEqual(Listen.objects.get().client, "navidrome")
        now = {"listen_type": "playing_now", "payload": [lb(T0, track="Other")]}
        self.post(now, **self.auth)
        self.assertEqual(Listen.objects.count(), 1)
        self.assertEqual(self.post(body).status_code, 401)
        self.assertEqual(
            self.post({"listen_type": "single"}, **self.auth).status_code, 400
        )
        bad = {"listen_type": "single", "payload": [{"x": 1}]}
        self.assertEqual(self.post(bad, **self.auth).status_code, 400)
        many = {"listen_type": "import", "payload": [lb(T0)] * 1001}
        self.assertEqual(self.post(many, **self.auth).status_code, 400)

    def test_non_json_body(self):
        """Garbage is a 400, not a 500."""
        r = self.client.post(
            "/1/submit-listens",
            "not json",
            content_type="application/json",
            **self.auth,
        )
        self.assertEqual(r.status_code, 400)


class PageTests(TestCase):
    """Music pages and the Homepage summary."""

    def setUp(self):
        """Log in with some listens."""
        self.user = get_user_model().objects.create_user("p", password="p")  # noqa: S106
        self.client.login(username="p", password="p")  # noqa: S106
        now = datetime.now(UTC)
        for i in range(3):
            record(
                self.user,
                "a",
                str(i),
                now - timedelta(days=i),
                "Yoko Kanno",
                "Tank!",
                release="Bebop",
                played_ms=60000,
            )

    def test_pages_render(self):
        """Overview, artist, rewind and import pages show the data."""
        page = self.client.get(reverse("ml_music", args=["p"]) + "?period=all")
        self.assertContains(page, "Yoko Kanno")
        artist = reverse("ml_artist", args=["p"])
        self.assertContains(
            self.client.get(artist + "?name=yoko kanno", follow=True), "Top songs"
        )
        unknown = self.client.get(artist + "?name=nobody")
        self.assertEqual(unknown.status_code, 302)
        self.assertTrue(unknown["Location"].endswith("/music/artists"))
        self.assertEqual(self.client.get(unknown["Location"]).status_code, 200)
        year = datetime.now(UTC).year
        self.assertContains(
            self.client.get(reverse("ml_rewind", args=["p", year])), "Rewind"
        )
        self.assertEqual(
            self.client.get(reverse("ml_rewind", args=["p", 1999])).status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("ml_import_music", args=["p"])).status_code, 200
        )
        self.assertContains(page, 'href="/p/music"')

    def test_music_is_private_and_old_address_redirects(self):
        """Another user cannot open your music page; /ml/music/ moves on."""
        self.assertEqual(self.client.get("/someone-else/music").status_code, 404)
        self.assertRedirects(
            self.client.get("/ml/music/"), "/p/music", fetch_redirect_response=False
        )

    def test_homepage_summary_needs_token(self):
        """The summary needs the token header and returns flat numbers."""
        self.client.logout()
        self.assertEqual(self.client.get("/api/v1/homepage/summary").status_code, 401)
        r = self.client.get(
            "/api/v1/homepage/summary", HTTP_AUTHORIZATION=f"Token {self.user.token}"
        )
        data = r.json()
        self.assertEqual(data["listens_total"], 3)
        self.assertEqual(data["last_listen"], "Yoko Kanno - Tank!")
