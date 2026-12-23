"""Crawl the music pages like a user and fail on what a user would notice."""

import html
import re
from datetime import UTC, datetime
from urllib.parse import urldefrag, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase

from app.models import Item, MediaTypes, Movie, Sources, Status
from listens.ingest import record
from listens.models import Release

LINK = re.compile(r'<a\b[^>]*?href="([^"#][^"]*)"')
IMAGE = re.compile(r'<img\b[^>]*?src="([^"]+)"')
SKIP = ("/admin", "/accounts/logout", "/static", "/media/", "/search", "/details")
LIMIT = 150
HTTP_ERROR = 400


class CrawlTests(TestCase):
    """Follow every internal link from Home and the music page."""

    def setUp(self):
        """Create a user with listens, entities and one stored cover."""
        self.user = get_user_model().objects.create_user("c", password="c")  # noqa: S106
        for n in range(6):
            record(
                self.user,
                "test",
                f"ref{n}",
                datetime(2026, 1, 1 + n, tzinfo=UTC),
                "Artist A; Artist B" if n == 0 else f"Artist {n % 3}",
                f"Song {n}",
                release=f"Album {n % 2}",
            )
        Release.objects.filter(title="Album 0").update(
            cover_url="https://img.test/a.jpg"
        )
        item = Item.objects.create(
            media_id="9",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="none.svg",
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.COMPLETED.value,
            score=9,
            notes="Great film.",
            end_date=datetime(2026, 1, 2, tzinfo=UTC),
        )
        self.client.login(username="c", password="c")  # noqa: S106

    def crawl(self):
        """Return (pages, bad responses, image urls, per-page import link counts)."""
        queue, seen, bad, images, imports = (
            ["/", "/c/music", "/journal", "/c/movie", "/c/game"],
            set(),
            [],
            set(),
            {},
        )
        while queue and len(seen) < LIMIT:
            path = queue.pop(0)
            if path in seen:
                continue
            seen.add(path)
            reply = self.client.get(path)
            if reply.status_code in (301, 302):
                target = reply["Location"]
                if target.startswith("/"):
                    queue.append(target)
                continue
            if reply.status_code >= HTTP_ERROR:
                bad.append((path, reply.status_code))
                continue
            if "text/html" not in reply["Content-Type"]:
                continue
            body = reply.content.decode()
            links = [html.unescape(urldefrag(h)[0]) for h in LINK.findall(body)]
            imports[path] = len({h for h in links if h.endswith("/music/import")})
            queue += [h for h in links if h.startswith("/") and not h.startswith(SKIP)]
            images.update(i for i in IMAGE.findall(body) if i.startswith("/"))
        return seen, bad, images, imports

    def test_no_error_pages_dead_images_or_duplicate_imports(self):
        """Every reachable page answers, every image resolves, one import entry."""
        seen, bad, images, imports = self.crawl()
        self.assertGreater(len(seen), 8)
        self.assertEqual(bad, [])
        self.assertTrue(images, "music pages should show covers")
        for src in images:
            if src.startswith("/static"):
                continue
            reply = self.client.get(src)
            if reply.status_code in (301, 302):
                self.assertFalse(urlparse(reply["Location"]).path.endswith("/404"))
                continue
            self.assertEqual(reply.status_code, 200, src)
            self.assertTrue(reply["Content-Type"].startswith("image/"), src)
        self.assertTrue(all(n <= 1 for n in imports.values()), imports)
