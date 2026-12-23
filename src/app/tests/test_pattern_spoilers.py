"""P5: a ||spoilered|| word is never readable outside a spoiler element.

Every page the owner or a visitor can reach is read, with a spoiler in each
place words can be typed. Not judged: the box you type it in, and the exports
and REST API, which hand you your own source text.
"""

import re
from datetime import timedelta
from html.parser import HTMLParser
from http import HTTPStatus

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.management.commands.smoke import plain_paths, title_paths
from app.models import TV, Episode, GameRecord, Status
from app.tests.pattern_fixtures import TYPES, crawl, entry, item, model, offline
from catalog import backfill as catalog_backfill
from catalog.models import Work
from ledger import backfill as ledger_backfill
from listens.ingest import record
from listens.models import Note, Take
from social.models import Comment

# the hyphen keeps random tokens in the page from matching
WORD = re.compile(r"Zq-[a-z]+")
RAW = ("export", "api", "download")
# one of each way of writing a spoiler
NOTES = """plain ||Zq-plain||

||two lines
Zq-secondline||

| a | ||Zq-cell|| |

- ||Zq-bullet||

## ||Zq-heading||

> ||Zq-quote||

**||Zq-bold||** and ||[Zq-link](https://example.invalid/)||
"""
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}
VOID |= {"source", "track", "wbr"}


class Leaks(HTMLParser):
    """Collect spoiler words that can be read without opening a spoiler."""

    def __init__(self, html):
        """Parse the page."""
        super().__init__()
        self.found, self.open = [], []
        self.feed(html)

    def hidden(self):
        """Tell whether the current element is inside a spoiler or an input box."""
        return any(covered for _tag, covered in self.open)

    def handle_starttag(self, tag, attrs):
        """Note spoiler elements and read the attributes people can see."""
        a = dict(attrs)
        covered = tag == "textarea" or "ml-spoiler" in (a.get("class") or "").split()
        if not (covered or self.hidden()):
            for name, value in a.items():
                if not (tag == "input" and name == "value"):
                    self.found += WORD.findall(value or "")
        if tag not in VOID:
            self.open.append((tag, covered))

    def handle_endtag(self, tag):
        """Close the element, and any left open inside it."""
        for index in range(len(self.open) - 1, -1, -1):
            if self.open[index][0] == tag:
                del self.open[index:]
                return

    def handle_data(self, data):
        """Read text; a <summary> that says spoiler covers its <details>."""
        if self.open and self.open[-1][0] == "summary" and "poiler" in data:
            for index in range(len(self.open) - 2, -1, -1):
                if self.open[index][0] == "details":
                    self.open[index] = ("details", True)
                    break
        if not self.hidden():
            self.found += WORD.findall(data)


class SpoilerTests(TestCase):
    """One public owner with a spoiler everywhere words go."""

    @classmethod
    def setUpTestData(cls):
        """Write the same kind of note on everything."""
        cls.user = get_user_model().objects.create_superuser(
            "u",
            password="p",  # noqa: S106
            profile_private=False,
        )
        done = {"status": Status.COMPLETED.value, "score": 8, "notes": NOTES}
        for kind in TYPES:
            if kind != "tv":
                entry(cls.user, kind, end_date=timezone.now(), **done)
        season = entry(cls.user, "season", "s", **done)
        TV.objects.filter(pk=season.related_tv_id).update(
            notes=NOTES, score=8, commentary_view=TV.Commentary.EPISODE
        )
        Episode.objects.bulk_create(
            [
                Episode(
                    related_season=season,
                    item=item("episode", "s", season=1, episode=1),
                    notes=NOTES,
                    end_date=timezone.now() - timedelta(hours=1),
                )
            ]
        )
        GameRecord.objects.create(
            user=cls.user,
            item=item("game", "1"),
            kind="review",
            title="Run",
            text=NOTES,
        )
        # long enough to be cut off in previews, in the middle of the spoiler
        long = "||" + "Zq-long " * 100 + "||"
        entry(cls.user, "movie", "2", title="Long", **{**done, "notes": long})
        catalog_backfill.run()
        ledger_backfill.run()
        for work in Work.objects.all():
            Comment.objects.create(
                author=cls.user, work=work, body=NOTES, visibility="public"
            )
            Comment.objects.create(
                author=cls.user,
                work=work,
                body="Zq-flagged",
                spoiler=True,
                visibility="public",
            )
        listen, _ = record(cls.user, "koito", "1", timezone.now(), "A", "Song")
        words = {"user": cls.user, "track": listen.song, "visibility": "public"}
        Take.objects.create(text=NOTES, **words)
        Note.objects.create(text=NOTES, **words)

    def setUp(self):
        """Cut the network."""
        offline(self)

    def read(self, seeds, user, least):
        """Read every page and report each view that shows a hidden word."""
        leaks, count = {}, 0
        for url, view, response in crawl(self, seeds, user, per_view=12):
            count += 1
            kind = response.get("Content-Type", "")
            if (
                any(word in view for word in RAW)
                or response.status_code != HTTPStatus.OK
                or response.streaming
                or not kind.startswith(("text/", "application/"))
            ):
                continue
            body = response.content.decode(errors="ignore")
            found = Leaks(body).found if "html" in kind else WORD.findall(body)
            if found:
                leaks.setdefault(view, (url, sorted(set(found))))
        self.assertGreater(count, least, "the crawl stopped early")
        self.assertEqual(leaks, {})

    def public_seeds(self):
        """Return everything a visitor can be handed a link to."""
        names = ("public_home", "public_music", "public_journal", "public_library")
        names += ("public_llms", "public_wishlist", "ml_shared", "ml_feed", "now_json")
        seeds = [reverse(name, args=["u"]) for name in names]
        seeds += [reverse("media_feed", args=["u", kind]) for kind in TYPES]
        for kind in TYPES:
            for pk in model(kind).objects.values_list("item_id", flat=True):
                seeds.append(reverse("public_title", args=["u", pk]))
        return seeds

    def test_owner(self):
        """Your own pages hide it too."""
        seeds = {*plain_paths(), *title_paths(self.user), *self.public_seeds()}
        seeds |= {reverse("ml_work", args=[w.pk]) for w in Work.objects.all()}
        seeds |= {reverse("ml_comments", args=[w.pk]) for w in Work.objects.all()}
        seeds |= {reverse("show_commentary", args=[tv.pk]) for tv in TV.objects.all()}
        self.read(sorted(seeds), self.user, least=60)

    def test_visitor(self):
        """A stranger never reads it."""
        self.read(self.public_seeds(), None, least=15)
