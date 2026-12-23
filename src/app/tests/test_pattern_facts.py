"""P3: no date, comment, status or activity line that nobody entered or reported.

Intended, and so allowed here: starting a show (In progress) starts its next
season, and finishing one marks its released episodes as watched, undated.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app import activity, config
from app.models import Episode, Season
from app.tests.pattern_fixtures import (
    TYPES,
    Forms,
    model,
    providers,
    rolled_back,
)
from integrations.tests import test_pattern_sync as syncs

SOURCES = {
    "movie": "tmdb",
    "tv": "tmdb",
    "anime": "mal",
    "manga": "mal",
    "game": "igdb",
    "book": "openlibrary",
    "comic": "comicvine",
    "boardgame": "bgg",
}


class HandEntryTests(TestCase):
    """What the add and edit screens store when you type nothing."""

    def setUp(self):
        """One user, fake providers."""
        self.user = get_user_model().objects.create_user(username="u")
        self.client.force_login(self.user)
        providers(self)

    def add(self, kind, **changes):
        """Open the add screen of a new title and press Add."""
        page = self.client.get(
            reverse("track_modal", args=[SOURCES[kind], kind, "5"]), {"is_create": 1}
        )
        form = next(
            f
            for f in Forms(page.content.decode()).forms
            if "media_save" in f["attrs"].get("hx-post", "")
        )
        self.client.post(reverse("media_save"), {**form["data"], **changes})
        return model(kind).objects.get(user=self.user)

    def assert_nothing_invented(self, media):
        """No date, comment or score anywhere, and nothing counted as watched."""
        rows = [media, *Season.objects.all(), *Episode.objects.all()]
        for row in rows:
            self.assertIsNone(row.end_date, row)
            self.assertIsNone(getattr(row, "start_date", None), row)
            self.assertEqual(row.notes, "", row)
            self.assertIsNone(row.score, row)
        self.assertEqual(activity.recent(self.user), [])

    def test_adding_in_any_status_invents_nothing(self):
        """Each type, each status it offers, with no date typed or ticked."""
        for kind in TYPES:
            for status, _label in config.statuses_for(kind):
                with rolled_back(self, kind=kind, status=status):
                    media = self.add(kind, status=status)
                    self.assertEqual(media.status, status)
                    self.assert_nothing_invented(media)
                    if kind == "tv":
                        starts = status in ("In progress", "Completed")
                        self.assertEqual(bool(Season.objects.all()), starts)
                        self.assertEqual(
                            bool(Episode.objects.all()), status == "Completed"
                        )

    def test_saving_and_rating_are_not_activity(self):
        """Saving again, rating and commenting say nothing about watching."""
        for kind in TYPES:
            with rolled_back(self, kind=kind):
                media = self.add(kind, status="Completed")
                page = self.client.get(
                    reverse("track_modal", args=[SOURCES[kind], kind, "5"]),
                    {"instance_id": media.pk},
                )
                data = Forms(page.content.decode()).forms[0]["data"]
                self.client.post(reverse("media_save"), data)
                self.client.post(
                    reverse("update_media_score", args=[kind, media.pk]), {"score": 9.5}
                )
                self.client.post(
                    reverse("media_save"), {**data, "score": "9.5", "notes": "good"}
                )
                media.refresh_from_db()
                if kind != "tv":
                    self.assertIsNone(media.end_date)
                    self.assertIsNone(media.start_date)
                self.assertEqual(activity.recent(self.user), [])


class ImportFacts(syncs.ImporterTests):
    """The importers of the sync tests again, now judged on what they wrote."""

    def assert_sync_respects_you(self, sync):
        """Every date comes from the source, so none of them is from today."""
        sync()
        recently = timezone.now() - timedelta(days=2)
        corpus = "".join(p.read_text(errors="ignore") for p in syncs.MOCK.rglob("*.*"))
        for kind, pk in syncs.library(self.user):
            row = model(kind).objects.get(pk=pk)
            with self.subTest(kind=kind, title=str(row)):
                if kind not in ("tv", "season"):
                    for date in (getattr(row, "start_date", None), row.end_date):
                        self.assertFalse(date and date > recently, date)
                # a comment is the source's own words, never ours
                for line in row.notes.splitlines():
                    self.assertIn(line, corpus + "n note")
        # the source's own plays may show, on their own day, never as of now
        for line in activity.recent(self.user):
            self.assertLess(line["date"], recently, line["item"])


class JellyfinFacts(syncs.JellyfinHistoryTests):
    """Watch dates are the ones Jellyfin reports, not the time of the job."""

    def test_dates_are_the_plays(self):
        """The plays were yesterday; so is everything written."""
        self.sync()
        day = timezone.localdate() - timedelta(days=1)
        for kind, pk in syncs.library(self.user):
            row = model(kind).objects.get(pk=pk)
            if kind in ("movie", "episode"):
                with self.subTest(kind=kind):
                    self.assertEqual(timezone.localdate(row.end_date), day)
            self.assertEqual(row.notes, "")
