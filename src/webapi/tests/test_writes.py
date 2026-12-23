"""Editing the catalogue, listens, account and purge."""

from django.utils import timezone

from listens.ingest import record
from listens.models import Artist, Listen, Track
from webapi.tests.support import BASE, WebApiCase, bearer


class WriteTests(WebApiCase):
    """Writes need library:write and survive later scrobbles."""

    def setUp(self):
        """Give ana a write key and remember her song."""
        super().setUp()
        self.write = bearer(self.ana, ["library:write"])
        self.track = Track.objects.get(user=self.ana)
        self.artist = Artist.objects.get(user=self.ana)

    def _send(self, method, path, data=None, auth=None):
        call = getattr(self.client, method)
        return call(
            BASE + path,
            data or {},
            content_type="application/json",
            **(self.write if auth is None else auth),
        )

    def _scrobble(self, artist, track):
        return record(
            self.ana, "test", f"{artist}{track}", timezone.now(), artist, track
        )

    def test_rename_survives_the_next_scrobble(self):
        """The old and the new name both land on the renamed rows."""
        base = f"artist/{self.artist.pk}/aliases"
        self.assertEqual(self._send("post", base, {"alias": "New"}).status_code, 201)
        primary = self._send("patch", base + "/primary", {"alias": "New"})
        self.assertEqual(primary.status_code, 204)
        for name, title in (("Ana Artist", "Next"), ("New", "Other")):
            listen, _ = self._scrobble(name, title)
            self.assertEqual(list(listen.song.artists.all()), [self.artist])
        self.assertEqual(Artist.objects.filter(user=self.ana).count(), 1)

    def test_merge_keeps_matching_the_old_song(self):
        """A scrobble of a merged song lands on the target."""
        other = self._scrobble("Ana Artist", "Live Version")[0].song
        path = f"track/{self.track.pk}/merge"
        done = self._send("post", path, {"merge_from_id": other.pk})
        self.assertEqual(done.status_code, 204)
        listen = record(
            self.ana, "x", "1", timezone.now(), "Ana Artist", "Live Version"
        )[0]
        self.assertEqual(listen.song_id, self.track.pk)

    def test_scope_and_owner(self):
        """A read key cannot write, and ben's rows are not there for ana."""
        path = f"track/{self.track.pk}"
        self.assertEqual(self._send("delete", path, auth=self.read).status_code, 403)
        ben = Track.objects.get(user=self.ben)
        self.assertEqual(self._send("delete", f"track/{ben.pk}").status_code, 404)
        self.assertEqual(self._send("delete", path).status_code, 204)
        self.assertEqual(
            Listen.objects.filter(user=self.ana, deleted_at=None).count(), 0
        )

    def test_add_and_delete_a_listen(self):
        """A listen is added once and deleted by track and second."""
        body = {"track_id": self.track.pk, "unix": 1_700_000_000}
        for _ in range(2):
            self.assertEqual(self._send("post", "listens", body).status_code, 201)
        added = Listen.objects.filter(user=self.ana, client="Koito Web UI")
        self.assertEqual(added.count(), 1)
        query = f"listens?track_id={self.track.pk}&unix=1700000000"
        self.assertEqual(self._send("delete", query).status_code, 204)
        self.assertIsNotNone(added.get().deleted_at)

    def test_image_url_only(self):
        """An address is stored; uploads and other schemes are refused."""
        path = f"artist/{self.artist.pk}/image"
        good = self._send("patch", path, {"image_url": "https://example.org/a.png"})
        self.assertEqual(good.status_code, 200)
        self.assertEqual(
            self.client.get(f"/image/{good.json()['image']}/xs.webp").status_code, 302
        )
        bad = self._send("patch", path, {"image_url": "file:///etc/passwd"})
        self.assertEqual(bad.status_code, 400)

    def test_purge_needs_keys_manage(self):
        """library:write cannot purge; keys:manage purges only the caller."""
        self.assertEqual(self._send("delete", "data").status_code, 403)
        manage = bearer(self.ana, ["keys:manage"])
        self.assertEqual(self._send("delete", "data", auth=manage).status_code, 204)
        self.assertFalse(Listen.objects.filter(user=self.ana).exists())
        self.assertTrue(Listen.objects.filter(user=self.ben).exists())
