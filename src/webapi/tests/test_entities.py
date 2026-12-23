"""Artist, album and track reads and the signed cover route."""

from webapi.tests.support import BASE, WebApiCase, bearer


class EntityTests(WebApiCase):
    """Each read answers for the owner and 404s for anyone else."""

    def test_reads_and_isolation(self):
        """The model, aliases, artists and interest of the caller's own track."""
        listen = self.client.get(BASE + "listens", **self.read).json()["items"][0]
        track = BASE + f"track/{listen['track']['id']}"
        model = self.client.get(track, **self.read).json()
        self.assertEqual(model["title"], "Ana Song")
        self.assertTrue(self.client.get(track + "/aliases", **self.read).json())
        self.assertTrue(self.client.get(track + "/artists", **self.read).json())
        buckets = self.client.get(track + "/interest?buckets=4", **self.read).json()
        self.assertEqual(sum(b["listen_count"] for b in buckets), 1)
        other = bearer(self.ben, ["listens:read"])
        self.assertEqual(self.client.get(track, **other).status_code, 404)
        cover = self.client.get(model["image"]["small"])
        self.assertIn(cover.status_code, (200, 302))

    def test_forged_image_id_gets_placeholder(self):
        """An unsigned id never reaches a release."""
        url = "/image/11111111-1111-1111-1111-111111111111/small.webp"
        response = self.client.get(url)
        self.assertEqual(response.headers["Content-Type"], "image/svg+xml")
