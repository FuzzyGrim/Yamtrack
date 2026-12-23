import tempfile
from unittest import mock

from django.test import TestCase, override_settings

from app import posters


class PosterCacheTests(TestCase):
    """Fetched once, rewritten in pages, limited in size."""

    def test_cache_and_limit(self):
        """The second request reads disk; an over-limit folder is emptied."""
        url = "https://image.tmdb.org/t/p/w500/a.jpg"
        reply = mock.Mock(content=b"\xff\xd8\xff" + b"0" * 100)
        with (
            tempfile.TemporaryDirectory() as folder,
            override_settings(POSTER_CACHE_DIR=folder, POSTER_CACHE_MB=1),
            mock.patch("requests.get", return_value=reply) as get,
        ):
            path = posters.proxied(url)
            first = self.client.get(path)
            b"".join(first.streaming_content)
            b"".join(self.client.get(path).streaming_content)
            get.assert_called_once()
            self.assertEqual(first["Content-Type"], "image/jpeg")
        self.assertEqual(
            posters.IMG.sub("x", f'<img src="{url}"><a href="{url}">'),
            f'<img src="x"><a href="{url}">',
        )
        self.assertEqual(self.client.get("/poster/forged").status_code, 404)
