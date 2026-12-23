"""Write one user's public pages to a folder of plain files (a time capsule)."""

import re
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management.base import BaseCommand, CommandError
from django.test import Client
from django.utils import timezone

from users.models import User

LINK = re.compile(r'(?<=href=")[^"#]*(?=["#])')
ASSET = re.compile(r'(?<=(?:src|ref)=")/static/[^"?]+')


class Command(BaseCommand):
    """Crawl the public pages as a visitor and save them."""

    help = "Export a user's public site as static HTML."

    def add_arguments(self, parser):
        """Take the user and the folder."""
        parser.add_argument("username")
        parser.add_argument("--out", default="")
        parser.add_argument("--max-pages", type=int, default=2000)

    def handle(self, *_args, **options):
        """Follow this user's public links until none are left."""
        name = options["username"]
        user = User.objects.filter(username=name, profile_private=False).first()
        if not user:
            msg = "No public profile with that name."
            raise CommandError(msg)
        out = Path(options["out"] or f"export-{name}-{timezone.localdate():%Y-%m-%d}")
        hosts = [h for h in settings.ALLOWED_HOSTS if h != "*"]
        client = Client(HTTP_HOST=hosts[0].lstrip(".") if hosts else "localhost")
        own = re.compile(rf"/(u/{name}/|{name}/(game|title)/)")
        start = f"/u/{name}/"
        queue, pages, assets = [start], {}, set()
        while queue and len(pages) < options["max_pages"]:
            path = queue.pop()
            if path in pages:
                continue
            response = client.get(path, follow=True, secure=True)
            if response.status_code != 200 or not response.get(  # noqa: PLR2004
                "Content-Type", ""
            ).startswith("text/html"):
                continue
            html = response.content.decode()
            pages[path] = html
            assets.update(ASSET.findall(html))
            for link in LINK.findall(html):
                target = urlsplit(link).path
                if own.match(target) and target not in pages:
                    queue.append(target)
        for path, html in pages.items():
            self._save(out, path, html, pages)
        for asset in assets:
            found = finders.find(asset.removeprefix("/static/"))
            if found:
                copy = out / asset.lstrip("/")
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(Path(found).read_bytes())
        self.stdout.write(f"{len(pages)} pages written to {out}")

    def _save(self, out, path, html, pages):
        """Write one page with relative links, so it opens straight from disk."""
        file = out / path.strip("/") / "index.html"
        up = "../" * len(path.strip("/").split("/"))

        def relative(match):
            target = urlsplit(match[0]).path
            if target in pages:
                return f"{up}{target.strip('/')}/index.html"
            return match[0]

        html = LINK.sub(relative, html)
        html = ASSET.sub(lambda m: up + m[0].lstrip("/"), html)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(html, encoding="utf-8")
