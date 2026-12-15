"""Look up missing album covers on the Cover Art Archive, politely."""

import time

import requests
from django.core.management.base import BaseCommand

from listens import covers
from listens.models import Release

PAUSE = 1.1  # MusicBrainz allows about one request per second


class Command(BaseCommand):
    """python manage.py fetch_covers [--limit N]."""

    help = "Find cover art for albums that have none. Each album is tried once."

    def add_arguments(self, parser):
        """Take an optional limit."""
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *_args, **options):
        """Try the next albums, one request a second, and print the counts."""
        todo = Release.objects.filter(cover_url="", cover_tried=False)[
            : options["limit"]
        ]
        found = 0
        for release in todo:
            try:
                url = covers.archive_url(release)
            except (requests.RequestException, ValueError):
                url = ""
            release.cover_url, release.cover_tried = url, True
            release.save(update_fields=["cover_url", "cover_tried", "mbid"])
            found += bool(url)
            time.sleep(PAUSE)
        self.stdout.write(f"tried {len(todo)}, found {found}")
