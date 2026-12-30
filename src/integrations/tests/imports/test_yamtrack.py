from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

import app.forms  # noqa: F401  # ensure app.forms is importable in isolation
from app.models import (
    TV,
    Anime,
    Book,
    Episode,
    Item,
    Manga,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from app.providers import services
from integrations.imports import (
    yamtrack,
)

mock_path = Path(__file__).resolve().parent.parent / "mock_data"
app_mock_path = (
    Path(__file__).resolve().parent.parent.parent.parent / "app" / "tests" / "mock_data"
)


class ImportYamtrack(TestCase):
    """Test importing media from Yamtrack CSV."""

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        with Path(mock_path / "import_yamtrack.csv").open("rb") as file:
            self.import_results = yamtrack.importer(file, self.user, "new")

    def test_import_counts(self):
        """Test basic counts of imported media."""
        self.assertEqual(Anime.objects.filter(user=self.user).count(), 1)
        self.assertEqual(Manga.objects.filter(user=self.user).count(), 1)
        self.assertEqual(TV.objects.filter(user=self.user).count(), 1)
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 1)
        self.assertEqual(Season.objects.filter(user=self.user).count(), 1)
        self.assertEqual(
            Episode.objects.filter(related_season__user=self.user).count(),
            24,
        )

    def test_historical_records(self):
        """Test historical records creation during import."""
        anime = Anime.objects.filter(user=self.user).first()
        self.assertEqual(anime.history.count(), 1)
        self.assertEqual(
            anime.history.first().history_date,
            datetime(2024, 2, 9, 10, 0, 0, tzinfo=UTC),
        )

        movie = Movie.objects.filter(user=self.user).first()
        self.assertEqual(movie.history.count(), 1)
        self.assertEqual(
            movie.history.first().history_date,
            datetime(2024, 2, 9, 15, 30, 0, tzinfo=UTC),
        )

        tv = TV.objects.filter(user=self.user).first()
        self.assertEqual(tv.history.count(), 1)
        self.assertEqual(
            tv.history.first().history_date,
            datetime(2024, 2, 9, 12, 0, 0, tzinfo=UTC),
        )

    def test_multiline_notes_are_preserved(self):
        """Test that quoted multiline notes keep embedded newlines."""
        csv_content = b""""media_id","source","media_type","title","image","season_number","episode_number","score","status","notes","start_date","end_date","progress","created_at","progressed_at"
"123192","tmdb","tv","The Crowded Room","https://image.tmdb.org/t/p/w500/vRmopCFp0j1eJGbILLsYsYzxmL8.jpg","","","","Completed","test
test","2026-05-14 11:09:00+00:00","2026-05-14 11:09:00+00:00","10","2026-05-14 11:09:26.617144+00:00","2026-05-14 11:09:00+00:00"
"""  # noqa: E501

        yamtrack.importer(BytesIO(csv_content), self.user, "new")

        tv = TV.objects.get(user=self.user, item__media_id="123192")
        self.assertEqual(tv.notes, "test\ntest")

    def test_missing_metadata_handling(self):
        """Test _handle_missing_metadata method directly."""
        test_rows = [
            # TV Show
            {
                "media_id": "1668",
                "source": "tmdb",
                "media_type": "tv",
                "title": "",
                "image": "",
                "season_number": "",
                "episode_number": "",
            },
            {
                "media_id": "1668",
                "source": "tmdb",
                "media_type": "season",
                "title": "",
                "image": "",
                "season_number": "2",
                "episode_number": "",
            },
            # Episode
            {
                "media_id": "1668",
                "source": "tmdb",
                "media_type": "episode",
                "title": "",
                "image": "",
                "season_number": "2",
                "episode_number": "5",
            },
        ]

        importer = yamtrack.YamtrackImporter(None, self.user, "new")

        for row in test_rows:
            # Make copies of original rows to verify they're modified
            original_row = row.copy()

            # Call the method directly
            importer._handle_missing_metadata(
                row,
                row["media_type"],
                row["season_number"],
                row["episode_number"],
            )

            self.assertNotEqual(row["title"], original_row["title"])
            self.assertNotEqual(row["image"], original_row["image"])


class ImportYamtrackEpisodeHistoryDate(TestCase):
    """Test that episode history dates fall back to end_date (issue #990)."""

    def setUp(self):
        """Create a user with no existing media."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

    def test_episode_history_date_falls_back_to_end_date(self):
        """Episodes have no progressed_at, so history_date should use end_date.

        Real Yamtrack exports leave the progressed_at column blank for episodes
        (the model has no such field). Without this fallback the activity
        heatmap credits the import day instead of the day watched (issue #990).
        """
        importer = yamtrack.YamtrackImporter(None, self.user, "new")
        row = {
            "media_id": "1668",
            "source": "tmdb",
            "media_type": "episode",
            "title": "Friends",
            "image": "http://image.tmdb.org/t/p/original/friends.jpg",
            "season_number": "1",
            "episode_number": "1",
            "score": "",
            "progress": "",
            "status": "",
            "start_date": "",
            "end_date": "2025-11-19 19:00:00+00:00",
            "notes": "",
            "progressed_at": "",
        }

        importer._process_row(row)

        episode_instance = importer.bulk_media["episode"][0]
        self.assertEqual(
            episode_instance._history_date,
            datetime(2025, 11, 19, 19, 0, 0, tzinfo=UTC),
        )


class ImportYamtrackPartials(TestCase):
    """Test importing yamtrack media with no ID."""

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        with Path(mock_path / "import_yamtrack_partials.csv").open("rb") as file:
            self.import_results = yamtrack.importer(file, self.user, "new")

    def test_import_counts(self):
        """Test basic counts of imported media."""
        self.assertEqual(Book.objects.filter(user=self.user).count(), 3)
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 1)

    def test_season_episode_search_by_title(self):
        """Test that seasons and episodes can be resolved by title (no media_id).

        This test verifies the fix that allows searching for SEASON and EPISODE
        media types by searching for the parent TV show on TMDB. Before the fix,
        services.search() didn't handle SEASON/EPISODE types and would fail with:
        UnboundLocalError: cannot access local variable 'response'
        """
        test_rows = [
            # Season with title only (no media_id)
            {
                "media_id": "",
                "source": "",
                "media_type": "season",
                "title": "Friends",
                "image": "",
                "season_number": "1",
                "episode_number": "",
            },
            # Episode with title only (no media_id)
            {
                "media_id": "",
                "source": "",
                "media_type": "episode",
                "title": "Friends",
                "image": "",
                "season_number": "1",
                "episode_number": "1",
            },
        ]

        importer = yamtrack.YamtrackImporter(None, self.user, "new")

        for row in test_rows:
            original_row = row.copy()

            importer._handle_missing_metadata(
                row,
                row["media_type"],
                int(row["season_number"]) if row["season_number"] else None,
                int(row["episode_number"]) if row["episode_number"] else None,
            )

            # Verify media_id was resolved from TMDB search
            self.assertNotEqual(row["media_id"], original_row["media_id"])
            self.assertEqual(str(row["media_id"]), "1668")  # Friends TV show ID
            self.assertEqual(row["source"], "tmdb")
            # Title and image should be populated from TMDB
            self.assertNotEqual(row["title"], "")
            self.assertNotEqual(row["image"], "")

    def test_end_dates(self):
        """Test end dates during import."""
        book = Book.objects.filter(user=self.user).first()
        self.assertEqual(book.history.count(), 1)
        bookqs = Book.objects.filter(
            user=self.user,
            item__title="Warlock",
        ).order_by("-end_date")
        books = list(bookqs)

        self.assertEqual(len(books), 3)
        self.assertEqual(
            books[0].end_date,
            datetime(2024, 5, 9, 0, 0, 0, tzinfo=UTC),
        )
        self.assertEqual(
            books[1].end_date,
            datetime(2024, 4, 9, 0, 0, 0, tzinfo=UTC),
        )
        self.assertEqual(
            books[2].end_date,
            datetime(2024, 3, 9, 0, 0, 0, tzinfo=UTC),
        )


class ImportYamtrackNewMode(TestCase):
    """Test that "new" mode only imports what is missing from Yamtrack."""

    HEADER = (
        '"media_id","source","media_type","title","image","season_number",'
        '"episode_number","score","progress","status","start_date","end_date",'
        '"notes","progressed_at"\n'
    )

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

    def get_item(self, media_type, media_id, season_number=None, episode_number=None):
        """Get or create an item."""
        item, _ = Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.TMDB.value
            if media_type != MediaTypes.ANIME.value
            else Sources.MAL.value,
            media_type=media_type,
            season_number=season_number,
            episode_number=episode_number,
            defaults={"title": "Title", "image": "https://example.com/image.jpg"},
        )
        return item

    def create_show(self, status, episodes):
        """Create an existing show with watched episodes of season 1."""
        tv = TV(
            item=self.get_item(MediaTypes.TV.value, "1668"),
            user=self.user,
            status=status,
        )
        TV.objects.bulk_create([tv])
        season = Season(
            item=self.get_item(MediaTypes.SEASON.value, "1668", 1),
            user=self.user,
            related_tv=tv,
            status=status,
        )
        Season.objects.bulk_create([season])
        Episode.objects.bulk_create(
            [
                Episode(
                    item=self.get_item(MediaTypes.EPISODE.value, "1668", 1, number),
                    related_season=season,
                    end_date=end_date,
                )
                for number, end_date in episodes
            ],
        )

    def row(self, media_type, media_id="1668", **fields):
        """Return a CSV row of the export."""
        values = {
            "media_id": media_id,
            "source": Sources.MAL.value
            if media_type == MediaTypes.ANIME.value
            else Sources.TMDB.value,
            "media_type": media_type,
            "title": "Title",
            "image": "https://example.com/image.jpg",
            "season_number": "",
            "episode_number": "",
            "score": "",
            "progress": "",
            "status": "",
            "start_date": "",
            "end_date": "",
            "notes": "",
            "progressed_at": "",
        }
        values.update(fields)
        return ",".join(f'"{value}"' for value in values.values()) + "\n"

    def run_import(self, *rows):
        """Run a Yamtrack import in "new" mode."""
        csv = self.HEADER + "".join(rows)
        return yamtrack.importer(BytesIO(csv.encode()), self.user, "new")

    def test_new_episode_added_to_existing_show(self):
        """Only the episodes missing from an existing show are imported."""
        watched = datetime(2024, 2, 9, 12, 0, tzinfo=UTC)
        self.create_show(Status.IN_PROGRESS.value, [(1, watched)])

        rows = (
            self.row(MediaTypes.TV.value, status=Status.IN_PROGRESS.value),
            self.row(
                MediaTypes.SEASON.value,
                season_number=1,
                status=Status.IN_PROGRESS.value,
                score="8",
            ),
            self.row(
                MediaTypes.EPISODE.value,
                season_number=1,
                episode_number=1,
                end_date="2024-02-09 12:02:00+00:00",
            ),
            self.row(
                MediaTypes.EPISODE.value,
                season_number=1,
                episode_number=2,
                end_date="2024-02-10 12:00:00+00:00",
            ),
        )
        imported_counts, _ = self.run_import(*rows)
        self.run_import(*rows)

        self.assertEqual(imported_counts, {MediaTypes.EPISODE.value: 1})
        self.assertEqual(TV.objects.filter(user=self.user).count(), 1)
        season = Season.objects.get(user=self.user)
        self.assertEqual(season.score, 8)
        self.assertEqual(
            Episode.objects.filter(related_season=season).count(),
            2,
        )

    def test_new_season_reopens_completed_show(self):
        """A new season of a completed show is added and reopens the show."""
        self.create_show(
            Status.COMPLETED.value,
            [(1, datetime(2024, 2, 9, tzinfo=UTC))],
        )

        self.run_import(
            self.row(MediaTypes.TV.value, status=Status.IN_PROGRESS.value),
            self.row(
                MediaTypes.SEASON.value,
                season_number=2,
                status=Status.IN_PROGRESS.value,
            ),
            self.row(
                MediaTypes.EPISODE.value,
                season_number=2,
                episode_number=1,
                end_date="2024-03-01 12:00:00+00:00",
            ),
        )

        tv = TV.objects.get(user=self.user)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)
        season = Season.objects.get(user=self.user, item__season_number=2)
        self.assertEqual(season.related_tv, tv)
        self.assertEqual(Episode.objects.filter(related_season=season).count(), 1)
        # The season with no new episodes stays completed
        self.assertEqual(
            Season.objects.get(user=self.user, item__season_number=1).status,
            Status.COMPLETED.value,
        )

    def test_movie_rewatch_is_added_once(self):
        """Only the watches of a movie missing from Yamtrack are imported."""
        Movie.objects.bulk_create(
            [
                Movie(
                    item=self.get_item(MediaTypes.MOVIE.value, "10494"),
                    user=self.user,
                    status=Status.COMPLETED.value,
                    progress=1,
                    end_date=datetime(2024, 2, 9, tzinfo=UTC),
                ),
            ],
        )

        rows = [
            self.row(
                MediaTypes.MOVIE.value,
                "10494",
                status=Status.COMPLETED.value,
                score="9",
                end_date=end_date,
            )
            for end_date in ("2024-02-09 00:00:00+00:00", "2024-06-01 00:00:00+00:00")
        ]
        self.run_import(*rows)
        self.run_import(*rows)

        movies = Movie.objects.filter(user=self.user)
        self.assertEqual(movies.count(), 2)
        self.assertTrue(all(movie.score == 9 for movie in movies))  # noqa: PLR2004

    def test_open_anime_is_completed(self):
        """An anime still open in Yamtrack is completed by the file."""
        Anime.objects.bulk_create(
            [
                Anime(
                    item=self.get_item(MediaTypes.ANIME.value, "1"),
                    user=self.user,
                    status=Status.IN_PROGRESS.value,
                    progress=5,
                    notes="Mine",
                ),
            ],
        )

        self.run_import(
            self.row(
                MediaTypes.ANIME.value,
                "1",
                status=Status.COMPLETED.value,
                progress="26",
                score="8",
                notes="Theirs",
                end_date="2024-02-09 00:00:00+00:00",
            ),
        )

        anime = Anime.objects.get(user=self.user)
        self.assertEqual(anime.status, Status.COMPLETED.value)
        self.assertEqual(anime.progress, 26)
        self.assertEqual(anime.score, 8)
        self.assertEqual(anime.notes, "Mine")
        self.assertEqual(anime.end_date, datetime(2024, 2, 9, tzinfo=UTC))

    @patch("integrations.imports.yamtrack.services.search")
    def test_title_only_row_matches_existing_media(self, mock_search):
        """A row without an ID is resolved before checking if it exists."""
        mock_search.return_value = {
            "results": [
                {
                    "title": "Perfect Blue",
                    "source": Sources.TMDB.value,
                    "media_id": 10494,
                    "image": "https://example.com/image.jpg",
                },
            ],
        }
        Movie.objects.bulk_create(
            [
                Movie(
                    item=self.get_item(MediaTypes.MOVIE.value, "10494"),
                    user=self.user,
                    status=Status.PLANNING.value,
                ),
            ],
        )

        self.run_import(
            self.row(
                MediaTypes.MOVIE.value,
                "",
                source="",
                title="Perfect Blue",
                image="",
                status=Status.COMPLETED.value,
                end_date="2024-02-09 00:00:00+00:00",
            ),
        )

        movie = Movie.objects.get(user=self.user)
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)

    def test_undated_entry_matches_dated_row(self):
        """A completed entry without end date gets the date of the same watch."""
        Movie.objects.bulk_create(
            [
                Movie(
                    item=self.get_item(MediaTypes.MOVIE.value, "10494"),
                    user=self.user,
                    status=Status.COMPLETED.value,
                    progress=1,
                ),
            ],
        )

        self.run_import(
            self.row(
                MediaTypes.MOVIE.value,
                "10494",
                status=Status.COMPLETED.value,
                end_date="2024-02-09 00:00:00+00:00",
            ),
        )

        movie = Movie.objects.get(user=self.user)
        self.assertEqual(movie.end_date, datetime(2024, 2, 9, tzinfo=UTC))

    def test_dated_entry_matches_undated_row(self):
        """A completed row without end date is the same as a dated entry."""
        Anime.objects.bulk_create(
            [
                Anime(
                    item=self.get_item(MediaTypes.ANIME.value, "1"),
                    user=self.user,
                    status=Status.COMPLETED.value,
                    progress=26,
                    end_date=datetime(2024, 2, 9, tzinfo=UTC),
                ),
            ],
        )

        self.run_import(
            self.row(
                MediaTypes.ANIME.value,
                "1",
                status=Status.COMPLETED.value,
                progress="26",
            ),
        )

        self.assertEqual(Anime.objects.filter(user=self.user).count(), 1)

    def test_existing_item_metadata_is_kept(self):
        """The title and image of an existing item aren't replaced by the file."""
        item = self.get_item(MediaTypes.MOVIE.value, "10494")
        Movie.objects.bulk_create(
            [Movie(item=item, user=self.user, status=Status.COMPLETED.value)],
        )

        self.run_import(
            self.row(
                MediaTypes.MOVIE.value,
                "10494",
                title="Old Title",
                image="https://example.com/old.jpg",
                status=Status.COMPLETED.value,
            ),
        )

        item.refresh_from_db()
        self.assertEqual(item.title, "Title")
        self.assertEqual(item.image, "https://example.com/image.jpg")

    @patch("integrations.imports.yamtrack.services.search")
    def test_rows_without_id_are_searched_if_they_have_an_image(self, mock_search):
        """Rows with only the ID missing don't share an item with a blank ID."""
        media_ids = {"Perfect Blue": "10494", "Paprika": "4977"}
        mock_search.side_effect = lambda _media_type, title, *_args, **_kwargs: {
            "results": [
                {
                    "title": title,
                    "source": Sources.TMDB.value,
                    "media_id": media_ids[title],
                    "image": "https://example.com/image.jpg",
                },
            ],
        }

        _, warnings = self.run_import(
            *[
                self.row(
                    MediaTypes.MOVIE.value,
                    "",
                    title=title,
                    status=Status.PLANNING.value,
                )
                for title in media_ids
            ],
        )

        self.assertEqual(warnings, "")
        self.assertEqual(
            dict(
                Movie.objects.filter(user=self.user).values_list(
                    "item__title",
                    "item__media_id",
                ),
            ),
            media_ids,
        )

    @patch("integrations.imports.yamtrack.services.search")
    def test_rows_without_match_are_skipped(self, mock_search):
        """A row that can't be identified doesn't stop the rest of the import."""
        mock_search.return_value = {"results": []}

        counts, warnings = self.run_import(
            self.row(
                MediaTypes.MOVIE.value,
                "",
                title="Unknown",
                status=Status.PLANNING.value,
            ),
            self.row(
                MediaTypes.MOVIE.value,
                "",
                title="",
                status=Status.PLANNING.value,
            ),
            self.row(
                MediaTypes.MOVIE.value,
                "10494",
                status=Status.PLANNING.value,
            ),
        )

        self.assertEqual(counts, {MediaTypes.MOVIE.value: 1})
        self.assertIn("No results found for Unknown", warnings)
        self.assertIn("Missing metadata for", warnings)
        self.assertFalse(Item.objects.filter(media_id="").exists())

    def test_manual_rows_without_id(self):
        """Manual items without an ID reuse the one of the media with their title."""
        existing = Item.objects.create(
            media_id=Item.generate_manual_id(),
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Home video",
            image=settings.IMG_NONE,
        )
        Movie.objects.bulk_create(
            [Movie(item=existing, user=self.user, status=Status.PLANNING.value)],
        )
        rows = [
            self.row(
                media_type,
                "",
                source=Sources.MANUAL.value,
                title=title,
                image=image,
                status="" if media_type == MediaTypes.EPISODE.value else status,
                **numbers,
            )
            for media_type, title, image, status, numbers in (
                (MediaTypes.MOVIE.value, "Home video", "", Status.PLANNING.value, {}),
                (
                    MediaTypes.MOVIE.value,
                    "Other",
                    "https://i.url/a.jpg",
                    Status.PLANNING.value,
                    {},
                ),
                (MediaTypes.TV.value, "Show", "", Status.IN_PROGRESS.value, {}),
                (
                    MediaTypes.SEASON.value,
                    "Show",
                    "",
                    Status.IN_PROGRESS.value,
                    {"season_number": "1"},
                ),
                (
                    MediaTypes.EPISODE.value,
                    "Show",
                    "",
                    "",
                    {"season_number": "1", "episode_number": "1"},
                ),
            )
        ]

        for _ in range(2):
            _, warnings = self.run_import(*rows)
            self.assertEqual(warnings, "")

        self.assertEqual(
            set(
                Movie.objects.filter(user=self.user).values_list(
                    "item__title",
                    "item__image",
                ),
            ),
            {("Home video", settings.IMG_NONE), ("Other", "https://i.url/a.jpg")},
        )
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 2)
        self.assertTrue(Movie.objects.filter(user=self.user, item=existing).exists())
        show = TV.objects.get(user=self.user)
        season = Season.objects.get(user=self.user)
        episode = Episode.objects.get(related_season=season)
        self.assertEqual(season.related_tv, show)
        self.assertEqual(season.item.media_id, show.item.media_id)
        self.assertEqual(episode.item.media_id, show.item.media_id)
        self.assertFalse(Item.objects.filter(media_id="").exists())

    @patch("integrations.imports.yamtrack.services.search")
    def test_title_only_row_overwrites_existing_media(self, mock_search):
        """In overwrite mode, a row without an ID replaces the matched media."""
        mock_search.return_value = {
            "results": [
                {
                    "title": "Perfect Blue",
                    "source": Sources.TMDB.value,
                    "media_id": 10494,
                    "image": "https://example.com/image.jpg",
                },
            ],
        }
        item = self.get_item(MediaTypes.MOVIE.value, "10494")
        Movie.objects.bulk_create(
            [
                Movie(item=item, user=self.user, status=Status.COMPLETED.value)
                for _ in range(2)
            ],
        )

        csv = self.HEADER + self.row(
            MediaTypes.MOVIE.value,
            "",
            source="",
            title="Perfect Blue",
            image="",
            status=Status.PLANNING.value,
        )
        yamtrack.importer(BytesIO(csv.encode()), self.user, "overwrite")

        movie = Movie.objects.get(user=self.user)
        self.assertEqual(movie.status, Status.PLANNING.value)

    def test_episode_without_show_and_season_rows(self):
        """The show and season missing for an episode are created."""
        rows = (
            self.row(
                MediaTypes.EPISODE.value,
                title="",
                image="",
                season_number=7,
                episode_number=7,
                end_date="2026-09-27 19:59:53+00:00",
            ),
        )
        _, warnings = self.run_import(*rows)

        self.assertEqual(warnings, "")
        tv = TV.objects.get(user=self.user)
        season = Season.objects.get(user=self.user)
        self.assertEqual(tv.item.title, "Friends")
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)
        self.assertEqual(season.related_tv, tv)
        self.assertEqual(season.item.season_number, 7)
        self.assertEqual(season.status, Status.IN_PROGRESS.value)
        self.assertEqual(season.episodes.get().item.episode_number, 7)
        self.assertEqual(
            season.history.get().history_date,
            datetime(2026, 9, 27, 19, 59, 53, tzinfo=UTC),
        )

    def test_episode_of_missing_season_added_to_existing_show(self):
        """Only the missing season is created for a show already in Yamtrack."""
        self.create_show(Status.IN_PROGRESS.value, [])

        self.run_import(
            self.row(MediaTypes.EPISODE.value, season_number=2, episode_number=1),
        )

        tv = TV.objects.get(user=self.user)
        season = Season.objects.get(user=self.user, item__season_number=2)
        self.assertEqual(season.related_tv, tv)
        self.assertEqual(season.episodes.count(), 1)

    def test_season_without_show_row(self):
        """The show missing for a season is created."""
        self.run_import(
            self.row(
                MediaTypes.SEASON.value,
                season_number=1,
                status=Status.COMPLETED.value,
            ),
        )

        season = Season.objects.get(user=self.user)
        self.assertEqual(season.status, Status.COMPLETED.value)
        self.assertEqual(season.related_tv, TV.objects.get(user=self.user))

    def test_episode_row_before_season_row(self):
        """The season row is used even if it comes after its episodes."""
        self.run_import(
            self.row(MediaTypes.EPISODE.value, season_number=1, episode_number=1),
            self.row(
                MediaTypes.SEASON.value,
                season_number=1,
                status=Status.PAUSED.value,
            ),
        )

        season = Season.objects.get(user=self.user)
        self.assertEqual(season.status, Status.PAUSED.value)
        self.assertEqual(season.episodes.count(), 1)

    def test_missing_show_created_before_seasons_of_existing_show(self):
        """A new show is created before any season, even one of another show."""
        self.create_show(Status.IN_PROGRESS.value, [])

        self.run_import(
            self.row(
                MediaTypes.SEASON.value,
                season_number=2,
                status=Status.PLANNING.value,
            ),
            self.row(
                MediaTypes.EPISODE.value,
                "1396",
                season_number=1,
                episode_number=1,
            ),
        )

        self.assertEqual(TV.objects.filter(user=self.user).count(), 2)
        self.assertEqual(Season.objects.filter(user=self.user).count(), 3)
        self.assertEqual(Episode.objects.get().related_season.item.media_id, "1396")

    def test_episode_skipped_if_show_cannot_be_fetched(self):
        """An episode is skipped with a warning if its show can't be fetched."""
        error = services.ProviderAPIError(Sources.TMDB.value, Exception("Down"))
        with patch.object(services, "get_media_metadata", side_effect=error):
            _, warnings = self.run_import(
                self.row(MediaTypes.EPISODE.value, season_number=1, episode_number=1),
                self.row(MediaTypes.MOVIE.value, "10494", status="Completed"),
            )

        self.assertIn("1668", warnings)
        self.assertEqual(Episode.objects.count(), 0)
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 1)

    def test_metadata_of_existing_items_is_never_replaced(self):
        """The title and image of an item are shared, so no mode replaces them."""
        for source in (Sources.TMDB.value, Sources.MANUAL.value):
            for mode in ("new", "overwrite", "invalid"):
                with self.subTest(source=source, mode=mode):
                    item, _ = Item.objects.get_or_create(
                        media_id="shared-id",
                        source=source,
                        media_type=MediaTypes.MOVIE.value,
                        defaults={
                            "title": "Original",
                            "image": "https://example.com/original.jpg",
                        },
                    )
                    csv = self.HEADER + self.row(
                        MediaTypes.MOVIE.value,
                        "shared-id",
                        source=source,
                        title="Replaced",
                        image="https://example.com/replaced.jpg",
                        status=Status.PLANNING.value,
                    )
                    yamtrack.importer(BytesIO(csv.encode()), self.user, mode)

                    item.refresh_from_db()
                    self.assertEqual(item.title, "Original")
                    self.assertEqual(item.image, "https://example.com/original.jpg")
                    self.assertTrue(
                        Movie.objects.filter(user=self.user, item=item).exists(),
                    )


class ImportYamtrackCustomCover(TestCase):
    """Test that custom covers survive an export and import round trip."""

    HEADER = (
        '"media_id","source","media_type","title","image","custom_image",'
        '"season_number","episode_number","score","progress","status",'
        '"start_date","end_date","notes","progressed_at"'
    )

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

    def import_rows(self, header, *rows):
        """Import an in-memory CSV file for the user."""
        content = "\n".join([header, *rows]).encode("utf-8")
        with patch("app.models.Item.fetch_releases", return_value=None):
            return yamtrack.importer(BytesIO(content), self.user, "new")

    def test_custom_image_is_imported(self):
        """The custom cover column is restored on the imported item."""
        custom_image = "https://image.tmdb.org/t/p/original/custom.jpg"
        self.import_rows(
            self.HEADER,
            f'"603","tmdb","movie","The Matrix","{custom_image}","{custom_image}",'
            '"","","","0","Completed","2024-02-09","2024-02-09","",""',
        )

        item = Item.objects.get(media_id="603", media_type="movie")
        self.assertEqual(item.custom_image, custom_image)
        self.assertEqual(item.image, custom_image)
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 1)

    def test_old_export_without_custom_image_column(self):
        """Exports made before custom covers existed still import."""
        header = self.HEADER.replace('"custom_image",', "")
        self.import_rows(
            header,
            '"603","tmdb","movie","The Matrix","https://image.tmdb.org/p.jpg",'
            '"","","","0","Completed","2024-02-09","2024-02-09","",""',
        )

        item = Item.objects.get(media_id="603", media_type="movie")
        self.assertEqual(item.custom_image, "")

    def test_empty_custom_image_keeps_existing_cover(self):
        """An empty custom cover column does not reset an existing one."""
        custom_image = "https://image.tmdb.org/t/p/original/custom.jpg"
        Item.objects.create(
            media_id="603",
            source="tmdb",
            media_type="movie",
            title="The Matrix",
            image=custom_image,
            custom_image=custom_image,
        )
        self.import_rows(
            self.HEADER,
            '"603","tmdb","movie","The Matrix","https://image.tmdb.org/p.jpg","",'
            '"","","","0","Completed","2024-02-09","2024-02-09","",""',
        )

        item = Item.objects.get(media_id="603", media_type="movie")
        self.assertEqual(item.custom_image, custom_image)
        self.assertEqual(item.image, custom_image)


class ImportYamtrackShowAdultTitles(TestCase):
    """Test the Yamtrack importer applies the adult titles preference."""

    @patch("integrations.imports.yamtrack.services.search", autospec=True)
    def test_title_search_uses_user_preference(self, mock_search):
        """A title lookup for a row without an ID follows the user preference."""
        user = get_user_model().objects.create_user(
            username="test",
            password="12345",  # noqa: S106
            show_adult_titles=False,
        )
        mock_search.return_value = {
            "results": [
                {
                    "title": "Perfect Blue",
                    "source": Sources.TMDB.value,
                    "media_id": 10494,
                    "image": "http://example.com/image.jpg",
                },
            ],
        }
        row = {
            "media_id": "",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.MOVIE.value,
            "title": "Perfect Blue",
            "image": "",
        }

        importer = yamtrack.YamtrackImporter(None, user, "new")
        importer._handle_missing_metadata(row, MediaTypes.MOVIE.value, "", "")

        self.assertEqual(row["media_id"], 10494)
        mock_search.assert_called_once_with(
            MediaTypes.MOVIE.value,
            "Perfect Blue",
            1,
            Sources.TMDB.value,
            show_adult_titles=False,
        )
