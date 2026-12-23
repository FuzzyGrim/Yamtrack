"""P4: no page or form answers with a server error, whatever the data looks like.

Every page the owner or a visitor can reach by following links is opened, and
every form on it is sent with the values it was drawn with.
"""

import sys
from datetime import UTC, datetime
from http import HTTPStatus
from urllib.parse import urljoin, urlsplit

from django.contrib.auth import get_user_model
from django.core.signals import got_request_exception
from django.test import TestCase
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone

from app.management.commands.smoke import plain_paths, title_paths
from app.models import Episode, GameRecord, Status, TitleNote
from app.tests.pattern_fixtures import (
    SKIP,
    TYPES,
    Forms,
    crawl,
    entry,
    item,
    offline,
    rolled_back,
)
from catalog import backfill as catalog_backfill
from integrations.models import ImportRun
from ledger import backfill as ledger_backfill
from listens.ingest import record
from listens.models import Note, Take
from lists.models import CustomList

TITLE = "A" * 180 + ' "quoted" <script>x</script> & %s {{ x }} ékezet 漢字 🎮'
NOTES = "||hidden|| | a | b |\n|---|\n\n```unclosed\n> quote [link](javascript:x) " * 3
OLD = datetime(1900, 1, 1, tzinfo=UTC)


class AwkwardDataTests(TestCase):
    """One owner whose library has everything that has tripped a page before."""

    @classmethod
    def setUpTestData(cls):
        """Fill every corner with odd values."""
        cls.user = get_user_model().objects.create_superuser(
            "u",
            password="p",  # noqa: S106
            profile_private=False,
            language="hu",
            rating_scale="thumbs",
        )
        cls.seed(cls.user)

    @staticmethod
    def seed(user):
        """Track three odd entries of each type, plus music, lists and records."""
        odd = (
            {"status": Status.COMPLETED.value, "score": 0, "notes": NOTES},
            {"status": Status.ACTIVE.value, "progress": 2**31 - 1},
            {
                "status": Status.IN_PROGRESS.value,
                "start_date": OLD,
                "end_date": timezone.now(),
                "start_precision": "year",
                "date_precision": "unknown",
            },
        )
        for kind in TYPES:
            for n, odd_fields in enumerate(odd):
                fields = dict(odd_fields)
                if kind == "tv":
                    fields = {
                        k: v
                        for k, v in fields.items()
                        if k in ("status", "score", "notes")
                    }
                entry(user, kind, str(n), title=f"{n} {TITLE}", **fields)
        season = entry(user, "season", "s", status="Completed", notes=NOTES)
        Episode.objects.bulk_create(
            [
                Episode(
                    related_season=season,
                    item=item("episode", "s", season=1, episode=1),
                    notes=NOTES,
                )
            ]
        )
        game = item("game", "0")
        GameRecord.objects.create(user=user, item=game, kind="system", title=TITLE)
        TitleNote.objects.create(user=user, item=game, warnings=TITLE[:300])
        shelf = CustomList.objects.create(owner=user, name=TITLE[:200])
        shelf.add_item(game)
        CustomList.objects.create(owner=user, name="empty")
        catalog_backfill.run()
        ledger_backfill.run()
        listen, _ = record(
            user, "koito", "1", timezone.now(), TITLE, TITLE, release=TITLE
        )
        record(user, "koito", "2", OLD, "?", "/")
        track = listen.song
        Take.objects.create(user=user, track=track, text=NOTES, visibility="public")
        Note.objects.create(user=user, track=track, text=NOTES, visibility="public")
        ImportRun.objects.create(
            user=user,
            source="mal",
            mode="new",
            warnings=NOTES,
            created=[["x", 1, ""]][:0],
        )

    def setUp(self):
        """Cut the network and keep what each crash raised."""
        offline(self)
        self.client.raise_request_exception = False
        self.errors = []

        def keep(**_kwargs):
            self.errors.append(repr(sys.exc_info()[1])[:300])

        got_request_exception.connect(keep, weak=False, dispatch_uid="ml_forms")
        self.addCleanup(got_request_exception.disconnect, dispatch_uid="ml_forms")

    def open_all(self, seeds, login):
        """Open every page; return the forms seen, what crashed and the count."""
        forms, broken, count = {}, {}, 0
        for url, _view, response in crawl(self, seeds, self.user if login else None):
            count += 1
            if response.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
                broken[url] = self.errors[-1:]
            if response.streaming or "html" not in response.get("Content-Type", ""):
                continue
            for form in Forms(response.content.decode()).forms:
                a = form["attrs"]
                action = a.get("hx-post") or a.get("hx-get") or a.get("action") or url
                post = "hx-post" in a or a.get("method", "").lower() == "post"
                action = urljoin(url, action)
                try:
                    target = resolve(urlsplit(action).path).view_name
                except Resolver404:
                    continue
                if not any(word in action for word in SKIP):
                    key = (target, post, tuple(sorted(form["data"])))
                    forms.setdefault(key, (action, post, form["data"], url))
        return forms, broken, count

    def submit(self, forms, login):
        """Send every form as drawn; return what crashed."""
        broken = {}
        for action, post, data, page in forms.values():
            if login:
                self.client.force_login(self.user)
            self.errors.clear()
            with rolled_back(self, form=action, on=page):
                send = self.client.post if post else self.client.get
                response = send(action, data, HTTP_REFERER=page)
            if response.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
                broken[f"{'POST' if post else 'GET'} {action}"] = self.errors[:1]
        return broken

    def check(self, seeds, login, least):
        """Crawl, submit, and list every failure at once."""
        forms, broken, count = self.open_all(seeds, login)
        broken |= self.submit(forms, login)
        self.assertGreater(count, least, "the crawl stopped early")
        self.assertEqual(broken, {})

    def test_owner(self):
        """Everything behind the login."""
        seeds = sorted({*plain_paths(), *title_paths(self.user)})
        self.check(seeds, login=True, least=60)

    def test_visitor(self):
        """The public side."""
        seeds = [
            reverse(name, args=["u"])
            for name in (
                "public_home",
                "public_music",
                "public_journal",
                "public_library",
                "public_llms",
                "public_wishlist",
            )
        ]
        self.check(seeds, login=False, least=8)
