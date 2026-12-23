"""Yamtrack compatible CSV, the full zip and the Letterboxd and StoryGraph imports."""

import csv
import io
import zipfile
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from app.models import (
    TV,
    Book,
    Episode,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from integrations.imports import letterboxd, storygraph
from integrations.imports.helpers import MediaImportError
from lists.models import CustomList
from users.models import User

# upstream Yamtrack src/app/models.py (dev, 133c7c29)
UPSTREAM_STATUSES = {"Completed", "In progress", "Planning", "Paused", "Dropped"}
UPSTREAM_TYPES = {
    "tv",
    "season",
    "episode",
    "movie",
    "anime",
    "manga",
    "game",
    "book",
    "comic",
    "boardgame",
}
UPSTREAM_SOURCES = {
    "tmdb",
    "mal",
    "anilist",
    "mangaupdates",
    "igdb",
    "openlibrary",
    "hardcover",
    "comicvine",
    "bgg",
    "manual",
}


class CompatTests(TestCase):
    """Every status, and only the requesting user's rows."""

    def setUp(self):
        """One movie per status for the user, one for a stranger."""
        self.user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        other = User.objects.create_user(username="other", password="x")  # noqa: S106
        for n, status in enumerate(Status.values):
            self._movie(self.user, n, status)
        self._movie(other, 99, Status.COMPLETED)
        CustomList.objects.create(name="mylist", owner=self.user)
        CustomList.objects.create(name="theirlist", owner=other)
        self.client.force_login(self.user)

    def _movie(self, user, n, status):
        item = Item.objects.create(
            media_id=str(n),
            source=Sources.TMDB,
            media_type=MediaTypes.MOVIE,
            title=f"Film {n}",
            image="https://i.test/x.jpg",
        )
        Movie.objects.bulk_create([Movie(user=user, item=item, status=status)])

    def _rows(self, query=""):
        response = self.client.get(reverse("export_csv") + query)
        text = b"".join(response.streaming_content).decode()
        return list(csv.DictReader(io.StringIO(text)))

    def test_yamtrack_rows_use_upstream_choices(self):
        """Every row passes upstream's choices; the full export keeps ours."""
        rows = self._rows("?yamtrack=1")
        self.assertEqual(len(rows), len(Status.values))
        for row in rows:
            self.assertIn(row["status"], UPSTREAM_STATUSES)
            self.assertIn(row["media_type"], UPSTREAM_TYPES)
            self.assertIn(row["source"], UPSTREAM_SOURCES)
        self.assertEqual({r["status"] for r in self._rows()}, set(Status.values))

    def test_full_zip(self):
        """The zip holds the user's tables and nobody else's."""
        response = self.client.get(reverse("export_service", args=["full"]))
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        text = {n: archive.read(n).decode() for n in archive.namelist()}
        for name in (
            "tracked_movie",
            "listens_listen",
            "ownership_possession",
            "social_comment",
            "ledger_plan",
            "sports_event",
            "ledger_opinion",
            "listens_track_artists",
            "lists_customlist_collaborators",
        ):
            self.assertIn(f"{name}.csv", text)
        self.assertIn("mylist", text["lists_customlist.csv"])
        self.assertNotIn("theirlist", text["lists_customlist.csv"])
        self.assertIn("Film 0", text["app_item.csv"])
        self.assertNotIn("Film 99", text["app_item.csv"])

    def test_simkl_rows(self):
        """Simkl's columns and words, with the furthest watched episode."""

        def item(media_type, **kwargs):
            return Item.objects.create(
                media_id="77",
                source=Sources.TMDB,
                media_type=media_type,
                title="Show",
                image="https://i.test/x.jpg",
                **kwargs,
            )

        show = TV(user=self.user, item=item(MediaTypes.TV), status=Status.IN_PROGRESS)
        TV.objects.bulk_create([show])
        season = Season(
            user=self.user,
            item=item(MediaTypes.SEASON, season_number=2),
            related_tv=show,
            status=Status.IN_PROGRESS,
        )
        Season.objects.bulk_create([season])
        episode = item(MediaTypes.EPISODE, season_number=2, episode_number=3)
        Episode.objects.bulk_create([Episode(item=episode, related_season=season)])

        response = self.client.get(reverse("export_service", args=["simkl"]))
        rows = list(csv.DictReader(io.StringIO(response.content.decode())))
        self.assertEqual(len(rows), len(Status.values) + 1)
        allowed = {"watching", "plan to watch", "completed", "dropped", "on hold"}
        self.assertLessEqual({r["Watchlist"] for r in rows}, allowed)
        tv = next(r for r in rows if r["Type"] == "tv")
        self.assertEqual(
            (tv["TMDB_ID"], tv["LastEpWatched"], tv["Watchlist"]),
            ("77", "S02E03", "watching"),
        )

    def test_pages_offer_the_new_files(self):
        """The export and import pages link to them."""
        page = self.client.get(reverse("export_data"))
        self.assertContains(page, "yamtrack")
        self.assertContains(page, reverse("export_service", args=["full"]))
        page = self.client.get(reverse("import_data"))
        self.assertContains(page, reverse("import_letterboxd"))
        self.assertContains(page, reverse("import_storygraph"))

    def test_letterboxd_diary(self):
        """Matched by name and year; a watchlist file is refused."""
        found = {
            "results": [
                {
                    "media_id": 500,
                    "title": "Solaris",
                    "image": "x",
                    "release_year": 2002,
                },
                {
                    "media_id": 501,
                    "title": "Solaris",
                    "image": "x",
                    "release_year": 1972,
                },
            ]
        }
        data = (
            b"Date,Name,Year,Letterboxd URI,Rating,Rewatch,Tags,Watched Date\n"
            b"2024-01-02,Solaris,1972,u,4.5,,,2024-01-01\n"
        )
        with mock.patch("app.providers.services.search", return_value=found):
            letterboxd.importer(io.BytesIO(data), self.user, "new")
        watch = Movie.objects.get(user=self.user, item__media_id="501")
        self.assertEqual((float(watch.score), watch.end_date.day), (9.0, 1))
        with self.assertRaises(MediaImportError):
            letterboxd.importer(
                io.BytesIO(b"Date,Name,Year,Letterboxd URI\n"), self.user, "new"
            )

    def test_storygraph(self):
        """Status, stars, date and review come across."""

        def found(_media_type, query, *_args):
            media_id = "8" if query in ("Emma", "9780141439587") else "7"
            return {"results": [{"media_id": media_id, "title": query, "image": "x"}]}

        data = (
            b"Title,Authors,ISBN/UID,Read Status,Date Added,Last Date Read,"
            b"Star Rating,Review\n"
            b"Dune,F H,9780441013593,paused,2024/01/01,2024/02/03,4.25,good\n"
            b"Emma,J A,9780141439587,to-read,,,,\n"
        )
        with mock.patch("app.providers.services.search", side_effect=found):
            storygraph.importer(io.BytesIO(data), self.user, "new")
        # a row with no dates at all must not stop the import
        self.assertEqual(Book.objects.filter(user=self.user).count(), 2)
        book = Book.objects.get(user=self.user, item__media_id="7")
        self.assertEqual(
            (book.status, float(book.score), book.notes),
            (Status.PAUSED, 8.5, "good"),
        )
