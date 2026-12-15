"""Music system: entities, adapters, commmentary pages, now playing, links."""

import json
from datetime import UTC, datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from listens import covers, entities, importers, links, now, parsers
from listens.ingest import record
from listens.models import Artist, Listen, Note, NowPlaying, Release, Take, Track

T0 = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


def make_listens(
    user, count=3, artist="QARAN • Badshah", track="Song", release="Album"
):
    """Record a few listens of one song."""
    for i in range(count):
        record(
            user, "t", f"{track}{i}", T0 + timedelta(days=i), artist, track,
            release=release, track_ms=200000,
        )  # fmt: skip


class SplitTests(TestCase):
    """Artist credits split into several artists."""

    def test_bullet_feat_and_slash_split(self):
        """QARAN and Badshah are two artists; a bare ampersand is one name."""
        self.assertEqual(
            entities.split_artists("QARAN • Badshah"), ["QARAN", "Badshah"]
        )
        self.assertEqual(entities.split_artists("A feat. B"), ["A", "B"])
        self.assertEqual(entities.split_artists("A / B; C"), ["A", "B", "C"])
        self.assertEqual(
            entities.split_artists("Earth, Wind & Fire"), ["Earth, Wind & Fire"]
        )
        self.assertEqual(entities.split_artists("A • a"), ["A"])


class EntityTests(TestCase):
    """Songs, albums and artists come from listens."""

    def setUp(self):
        """Create a user with listens."""
        self.user = get_user_model().objects.create_user("m", password="m")  # noqa: S106
        make_listens(self.user)

    def test_ingest_links_song_album_and_two_artists(self):
        """One credit string makes two artists, one song and one album."""
        self.assertEqual(Artist.objects.count(), 2)
        self.assertEqual(Track.objects.count(), 1)
        self.assertEqual(Release.objects.count(), 1)
        track = Track.objects.get()
        self.assertEqual(track.artists.count(), 2)
        self.assertEqual(track.release.title, "Album")
        self.assertEqual(Listen.objects.filter(song=track).count(), 3)

    def test_backfill_is_repeatable(self):
        """Clearing the links and running backfill restores them, twice."""
        Listen.objects.update(song=None)
        Track.objects.all().delete()
        first = entities.backfill()
        self.assertEqual(first["left"], 0)
        again = entities.backfill()
        self.assertEqual(again["songs"], 0)
        call_command("backfill_music")
        self.assertEqual(Track.objects.count(), 1)

    def test_merge_artists(self):
        """Merging folds songs and commentary into the target."""
        a, b = Artist.objects.order_by("id")
        Take.objects.create(user=self.user, artist=a, text="x")
        self.assertTrue(entities.merge_artists(a, b))
        self.assertEqual(Artist.objects.count(), 1)
        self.assertEqual(Take.objects.get().artist, b)
        self.assertFalse(entities.merge_artists(b, b))


class AdapterTests(TestCase):
    """YouTube Music and CSV history import."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("a", password="a")  # noqa: S106

    def test_youtube_music_takeout(self):
        """Watched songs become listens; videos and ads are skipped."""
        data = [
            {
                "header": "YouTube Music",
                "title": "Watched Tank!",
                "titleUrl": "https://music.youtube.com/watch?v=1",
                "subtitles": [{"name": "Yoko Kanno - Topic"}],
                "time": "2026-02-01T10:00:00.000Z",
            },
            {
                "header": "YouTube Music",
                "title": "Searched for x",
                "time": "2026-02-01T10:00:00Z",
            },
        ]
        counts = importers.import_file(
            self.user, "watch-history.json", json.dumps(data).encode()
        )
        self.assertEqual(counts["new"], 1)
        self.assertEqual(counts["skipped"], 1)
        listen = Listen.objects.get()
        self.assertEqual((listen.artist, listen.track), ("Yoko Kanno", "Tank!"))
        self.assertIsNotNone(listen.song)

    def test_csv(self):
        """A CSV with a unix time imports, and repeating it is safe."""
        body = b"Artist,Track,Album,Time\nBadshah,Genda Phool,Single,1767268800\n"
        first = importers.import_file(self.user, "my.csv", body)
        again = importers.import_file(self.user, "my.csv", body)
        self.assertEqual((first["new"], again["new"], again["merged"]), (1, 0, 1))
        self.assertEqual(Release.objects.get().title, "Single")

    def test_parsers_reject_bad_shapes(self):
        """A malformed record is a ValueError, never a crash."""
        with self.assertRaises(ValueError):
            parsers.ytmusic({"title": "Watched x", "subtitles": "no", "time": "nope"})
        self.assertIsNone(parsers.table({"artist": "a"}))


class PageTests(TestCase):
    """Every music page renders and commentary round-trips."""

    def setUp(self):
        """Log in with some listens."""
        self.user = get_user_model().objects.create_user("p", password="p")  # noqa: S106
        self.client.login(username="p", password="p")  # noqa: S106
        make_listens(self.user, 6)
        self.track = Track.objects.get()
        self.release = Release.objects.get()
        self.artist = Artist.objects.order_by("id").first()

    def get(self, route, *args, **query):
        """GET a music page for this user."""
        return self.client.get(reverse(route, args=["p", *args]), query)

    def test_history_lists_and_details(self):
        """Lists in both layouts and the three detail pages render."""
        for name in ("ml_music", "ml_artists", "ml_albums", "ml_songs"):
            self.assertEqual(self.get(name).status_code, 200, name)
        for layout in ("grid", "list"):
            page = self.get(
                "ml_songs", layout=layout, q="song", sort="recent", period="all"
            )
            self.assertContains(page, "Song")
        self.assertContains(self.get("ml_artists", layout="grid"), "QARAN")
        self.assertContains(self.get("ml_albums"), "Album")
        for name, obj in (
            ("ml_artist_page", self.artist),
            ("ml_album_page", self.release),
            ("ml_track_page", self.track),
        ):
            page = self.get(name, obj.pk)
            self.assertContains(page, "Your take")
            self.assertContains(page, "Elsewhere")
        for i in range(5):
            record(
                self.user,
                "t",
                f"x{i}",
                T0 + timedelta(hours=i),
                "QARAN • Badshah",
                f"Other{i}",
                release="Album",
            )
        self.assertContains(
            self.get("ml_album_page", self.release.pk), "Played through"
        )

    def test_take_round_trip(self):
        """Save, change and remove a take; the feed and list show it."""
        url = reverse("ml_take", args=["p", "song", self.track.pk])
        self.client.post(
            url,
            {
                "rating": "4.5",
                "text": "Great bass",
                "loved": "on",
                "tags": "Gym, gym, night",
            },
        )
        take = Take.objects.get()
        self.assertEqual(
            (str(take.rating), take.loved, take.tags), ("9.0", True, ["gym", "night"])
        )
        self.assertContains(self.get("ml_commentary"), "Great bass")
        self.assertContains(self.get("ml_songs"), "Great bass")
        self.assertContains(self.get("ml_track_page", self.track.pk), "4.5 stars")
        self.client.post(url, {"text": "Changed"})
        self.assertEqual(Take.objects.get().text, "Changed")
        self.client.post(url, {"delete": "1"})
        self.assertEqual(Take.objects.count(), 0)
        self.client.post(reverse("ml_take", args=["p", "album", self.release.pk]), {})
        self.assertEqual(Take.objects.count(), 0)

    def test_note_and_reactions(self):
        """A reaction note is stored, listed and deletable; bad input is refused."""
        url = reverse("ml_note_add", args=["p", self.track.pk])
        listen = Listen.objects.first()
        self.client.post(
            url, {"reaction": "fire", "text": "that drop", "listen": listen.pk}
        )
        self.client.post(url, {"reaction": "bogus"})
        note = Note.objects.get()
        self.assertEqual((note.reaction, note.listen_id), ("fire", listen.pk))
        self.assertContains(self.get("ml_commentary"), "that drop")
        self.client.post(reverse("ml_note_delete", args=["p", note.pk]))
        self.assertEqual(Note.objects.count(), 0)

    def test_open_redirect_is_refused(self):
        """A next address on another host is ignored."""
        url = reverse("ml_take", args=["p", "song", self.track.pk])
        r = self.client.post(url, {"loved": "on", "next": "https://evil.example/"})
        self.assertTrue(r["Location"].startswith("/p/music/song/"))

    def test_search_merge_and_old_address(self):
        """Commentary search finds history; merge works; ?name= redirects."""
        self.assertContains(self.get("ml_commentary", q="badshah"), "Artist: Badshah")
        a, b = Artist.objects.order_by("id")
        r = self.client.post(
            reverse("ml_artist_merge", args=["p", a.pk]), {"into": b.name}
        )
        self.assertEqual(Artist.objects.count(), 1)
        self.assertEqual(r.status_code, 302)
        old = self.get("ml_artist", name="badshah")
        self.assertEqual(old.status_code, 302)

    def test_private_and_not_found(self):
        """Other users' pages and ids are 404."""
        other = get_user_model().objects.create_user("q", password="q")  # noqa: S106
        record(other, "t", "1", T0, "Zed", "Zap")
        self.assertEqual(self.client.get("/q/music/artists").status_code, 404)
        zap = Track.objects.get(user=other)
        self.assertEqual(self.get("ml_track_page", zap.pk).status_code, 404)

    def test_album_work_link(self):
        """The work page is created once and linked to the album."""
        url = reverse("ml_album_work", args=["p", self.release.pk])
        first = self.client.post(url)
        self.release.refresh_from_db()
        self.assertRedirects(
            first,
            reverse("ml_work", args=[self.release.work_id]),
            fetch_redirect_response=False,
        )
        self.client.post(url)
        self.assertEqual(self.release.work.kind, "album")

    def test_connections_and_import_pages(self):
        """Connections lists sources and adapters."""
        page = self.get("ml_connections")
        self.assertContains(page, "YouTube Music")
        self.assertContains(page, "playing-now")
        self.assertEqual(self.get("ml_import_music").status_code, 200)

    def test_cover_404_without_navidrome(self):
        """No server and no stored URL means no cover."""
        self.assertEqual(self.get("ml_cover", self.release.pk).status_code, 404)
        self.release.cover_url = "https://coverartarchive.org/x.jpg"
        self.release.save()
        self.assertEqual(self.get("ml_cover", self.release.pk).status_code, 302)


class NowPlayingTests(TestCase):
    """playing_now is stored, shown and served."""

    def setUp(self):
        """Create a user with a token."""
        self.user = get_user_model().objects.create_user("n", password="n")  # noqa: S106
        self.auth = {"HTTP_AUTHORIZATION": f"Token {self.user.token}"}

    def submit(self, payload):
        """POST a playing_now submission."""
        return self.client.post(
            "/1/submit-listens",
            json.dumps({"listen_type": "playing_now", "payload": payload}),
            content_type="application/json",
            **self.auth,
        )

    @mock.patch("listens.relay.forward")
    def test_store_serve_and_display(self, _forward):
        """The track shows on the API, the card and the display; it expires."""
        item = {
            "track_metadata": {
                "artist_name": "Yoko Kanno",
                "track_name": "Tank!",
                "release_name": "Bebop",
                "additional_info": {"duration_ms": 200000},
            }
        }
        self.assertEqual(self.submit([item]).status_code, 200)
        self.assertEqual(NowPlaying.objects.count(), 1)
        got = self.client.get("/1/user/n/playing-now", **self.auth).json()
        self.assertEqual(got["payload"]["count"], 1)
        self.assertEqual(
            self.client.get("/1/user/other/playing-now", **self.auth).status_code, 401
        )
        self.client.login(username="n", password="n")  # noqa: S106
        self.assertContains(self.client.get(reverse("ml_now", args=["n"])), "Tank!")
        self.assertContains(
            self.client.get(reverse("ml_now_card", args=["n"])), "Playing now"
        )
        NowPlaying.objects.update(started_at=datetime.now(UTC) - timedelta(hours=1))
        self.assertIsNone(now.current(self.user))
        self.assertContains(self.client.get(reverse("ml_now", args=["n"])), "Nothing")

    @mock.patch("listens.relay.forward")
    def test_junk_is_ignored(self, _forward):
        """A bad payload stores nothing and does not fail the player."""
        self.assertEqual(self.submit([{"track_metadata": {}}]).status_code, 200)
        self.assertEqual(self.submit([]).status_code, 200)
        self.assertEqual(NowPlaying.objects.count(), 0)


class LinkAndCoverTests(TestCase):
    """Outbound links and cover lookups."""

    def setUp(self):
        """Create an album."""
        self.user = get_user_model().objects.create_user("l", password="l")  # noqa: S106
        make_listens(self.user, 1, artist="Yoko Kanno", track="Tank!", release="Bebop")
        self.release = Release.objects.get()

    def test_links(self):
        """Every subject gets MusicBrainz, Last.fm and YouTube Music links."""
        for subject, fn in (
            (Artist.objects.get(), links.for_artist),
            (self.release, links.for_release),
            (Track.objects.get(), links.for_track),
        ):
            labels = [label for label, _ in fn(subject)]
            self.assertEqual(labels[0], "MusicBrainz")
            self.assertIn("Last.fm", labels)
            self.assertIn("YouTube Music", labels)
        with self.settings(NAVIDROME_URL="http://nd:4533"):
            self.release.nav_id = "abc"
            self.assertEqual(links.for_release(self.release)[0][0], "Navidrome")

    def test_navidrome_and_archive_lookups(self):
        """The album id is found by title and artist; the archive needs a high score."""
        reply = mock.Mock()
        reply.json.return_value = {
            "subsonic-response": {
                "searchResult3": {
                    "album": [{"id": "9", "name": "Bebop", "artist": "Yoko Kanno"}]
                }
            }
        }
        with self.settings(NAVIDROME_URL="http://nd", NAVIDROME_API_KEY="k"):
            self.assertEqual(
                covers.navidrome_id(self.release, get=lambda *_a, **_k: reply), "9"
            )
        good = mock.Mock()
        good.json.return_value = {"release-groups": [{"id": "mb1", "score": 100}]}
        weak = mock.Mock()
        weak.json.return_value = {"release-groups": [{"id": "mb2", "score": 40}]}
        self.assertIn(
            "mb1", covers.archive_url(self.release, get=lambda *_a, **_k: good)
        )
        self.assertEqual(
            covers.archive_url(self.release, get=lambda *_aa, **_k: weak), ""
        )
