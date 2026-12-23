"""Rip queue, catch-up list, backup hooks and the sidebar."""

import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import TV, Item, Status
from catalog.models import Kind, Work
from events.models import Event
from ledger import policy, queues
from ledger.models import Progress
from ownership.models import Availability, Possession
from relations.models import Franchise, FranchiseMembership


class QueueTests(TestCase):
    """Rip queue and catch-up."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("q", password="x")  # noqa: S106

    def test_rip_queue(self):
        """A disc not on a server is queued; one on a server or sold is not."""
        a = Work.objects.create(kind=Kind.MOVIE, title="Disc")
        b = Work.objects.create(kind=Kind.MOVIE, title="Ripped")
        c = Work.objects.create(kind=Kind.MOVIE, title="Sold")
        d = Work.objects.create(kind=Kind.GAME, title="Game disc")
        for w in (a, b, c, d):
            Possession.objects.create(user=self.user, work=w, form="blu-ray")
        Possession.objects.filter(work=c).update(disposed_on=date(2026, 1, 1))
        Availability.objects.create(
            user=self.user,
            work=b,
            system="jellyfin",
            system_item_id="1",
            last_seen=timezone.now(),
        )
        self.assertEqual([p.work.title for p in queues.rip_queue(self.user)], ["Disc"])

    def test_catch_up(self):
        """Only unseen, recent works in a franchise you follow show up."""
        today = date(2026, 12, 14)
        old = Work.objects.create(
            kind=Kind.MOVIE, title="Old", first_release_date=today - timedelta(days=400)
        )
        new = Work.objects.create(
            kind=Kind.MOVIE, title="New", first_release_date=today - timedelta(days=3)
        )
        seen = Work.objects.create(
            kind=Kind.MOVIE, title="Seen", first_release_date=today
        )
        other = Work.objects.create(
            kind=Kind.MOVIE, title="Other", first_release_date=today
        )
        mine = Franchise.objects.create(name="Mine")
        theirs = Franchise.objects.create(name="Theirs")
        for w in (old, new, seen):
            FranchiseMembership.objects.create(franchise=mine, work=w)
        FranchiseMembership.objects.create(franchise=theirs, work=other)
        Progress.objects.create(user=self.user, work=old, status="Completed")
        Progress.objects.create(user=self.user, work=seen, status="Planning")
        got = queues.catch_up(self.user, today=today)
        self.assertEqual([w.title for w in got], ["New"])

    def test_new_episodes_of_tracked_shows(self):
        """Aired, unwatched episodes of a tracked show are listed once per season."""
        item = {"media_id": "1", "source": "tmdb", "title": "Show", "image": "x"}
        season = Item.objects.create(media_type="season", season_number=2, **item)
        with mock.patch("events.tasks.reload_calendar.delay"):
            TV.objects.create(
                user=self.user,
                item=Item.objects.create(media_type="tv", **item),
                status=Status.PLANNING.value,
            )
        now = timezone.now()
        for number, days in ((1, -3), (2, 1), (3, 400)):
            Event.objects.create(
                item=season, content_number=number, datetime=now + timedelta(days=days)
            )
        rows = queues.new_episodes(self.user)
        self.assertEqual([r["episodes"] for r in rows], [[1, 2]])
        self.assertContains(self._page(), "S2 E1, E2")

    def _page(self):
        self.client.force_login(self.user)
        return self.client.get(reverse("ml_catch_up"))

    def test_pages_and_sidebar(self):
        """Pages load; the sidebar shows Franchises with an icon and no Browse link."""
        self.client.force_login(self.user)
        for name in ("ml_rip_queue", "ml_catch_up"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        page = self.client.get(reverse("ml_franchises")).content.decode()
        self.assertIn("Franchises", page)
        self.assertIn("Friends and plans", page)
        self.assertNotIn("Browse comics and books", page)
        self.assertIn("<svg", page.split(">Franchises<")[0][-900:])


class HookTests(TestCase):
    """After and failure commands."""

    def job(self, tmp, **extra):
        """Return a job writing into tmp."""
        return {"name": "t", "where": tmp, "what": ["exports"], **extra}

    def test_after_receives_path_and_failure_is_flagged(self):
        """A good command leaves the run ok; a bad one fails it and notifies."""
        with TemporaryDirectory() as tmp:
            mark = Path(tmp) / "mark.txt"
            copy = [
                sys.executable,
                "-c",
                "import sys,shutil;shutil.copy(sys.argv[1], sys.argv[2])",
                "{path}",
                str(mark),
            ]
            run = policy.run_job(self.job(tmp, after=copy))
            self.assertTrue(run.ok, run.detail)
            self.assertTrue(mark.exists())
            note = Path(tmp) / "note.txt"
            fail = [sys.executable, "-c", "import sys; sys.exit(3)"]
            tell = [
                sys.executable,
                "-c",
                "import sys;open(sys.argv[1],'w').write(sys.argv[2])",
                str(note),
                "{name}",
            ]
            run = policy.run_job(self.job(tmp, after=fail, on_failure=tell))
            self.assertFalse(run.ok)
            self.assertIn("exit 3", run.detail)
            self.assertEqual(note.read_text(), "t")
