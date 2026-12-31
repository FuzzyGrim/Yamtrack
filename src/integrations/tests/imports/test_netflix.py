import codecs
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils.timezone import get_current_timezone

from app.models import (
    TV,
    Episode,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from app.providers.services import ProviderAPIError
from integrations.imports import (
    netflix,
)
from integrations.imports.helpers import MediaImportError

mock_path = Path(__file__).resolve().parent.parent / "mock_data"


def get_provider_error(status_code):
    """Return the error raised when TMDB answers with the status code."""
    response = SimpleNamespace(status_code=status_code, text="")
    return ProviderAPIError(Sources.TMDB.value, SimpleNamespace(response=response))


class MockTMDBTestCase(TestCase):
    """Answer the TMDB calls from the movies and shows set by each test."""

    def setUp(self):
        """Create user and mock TMDB."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

        # titles by TMDB ID
        self.movies = {}
        self.shows = {}
        self.release_years = {}
        # episode names by TMDB ID and season number
        self.episodes = {}

        self.mock_search = self.mock_provider("search", self.search)
        self.mock_tv = self.mock_provider("tv", self.tv)
        self.mock_tv_with_seasons = self.mock_provider(
            "tv_with_seasons", self.tv_with_seasons
        )

    def mock_provider(self, name, side_effect):
        """Replace a function of the TMDB provider during the test."""
        patcher = patch(f"app.providers.tmdb.{name}", side_effect=side_effect)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def search(self, media_type, query, _page):
        """Return the media with the query in their title."""
        media = self.movies if media_type == MediaTypes.MOVIE.value else self.shows
        return {
            "results": [
                {
                    "media_id": media_id,
                    "title": title,
                    "image": "image.jpg",
                    "release_year": self.release_years.get(media_id),
                }
                for media_id, title in media.items()
                if query.lower() in title.lower()
            ]
        }

    def tv(self, media_id):
        """Return the metadata of a show with one season."""
        return {
            "title": self.shows[int(media_id)],
            "image": "image.jpg",
            "details": {"seasons": 1},
        }

    def tv_with_seasons(self, media_id, season_numbers):
        """Return the metadata of the seasons, with two episodes by default."""
        seasons = {}
        for season_number in season_numbers:
            names = self.episodes.get(
                (int(media_id), season_number), ["Pilot", "Finale"]
            )
            seasons[f"season/{season_number}"] = {
                "image": "image.jpg",
                "details": {"episodes": len(names)},
                "episodes": [
                    {"name": name, "episode_number": number, "still_path": None}
                    for number, name in enumerate(names, start=1)
                ],
            }
        return seasons


class ImportNetflix(MockTMDBTestCase):
    """Test importing media from Netflix watch history CSV."""

    def setUp(self):
        """Import the CSV file."""
        super().setUp()
        self.movies = {
            1: "Infinite",
            2: "Infinite",
            3: "Meet Joe Black",
            4: "The Old Guard 2",
        }
        self.shows = {
            1: "White Collar",
            2: "Travelers",
            3: "Doctor Who",
            4: "The Good Place",
        }
        self.episodes = {
            (1, 1): ["Pilot", "The Portrait", "Book of Hours"],
            (1, 2): ["Withdrawal"],
            (2, 1): ["Travelers", "Protocol 6"],
            (4, 1): ["Everything Is Fine"],
        }
        with Path(mock_path / "import_netflix.csv").open("rb") as file:
            self.import_results = netflix.importer(file, self.user, "new")

    def test_import_netflix_watch_history(self):
        """Test importing movies and TV shows from Netflix watch history CSV."""
        imported_counts, warnings = self.import_results

        self.assertEqual(imported_counts[MediaTypes.MOVIE.value], 3)
        self.assertEqual(imported_counts[MediaTypes.TV.value], 3)
        self.assertEqual(imported_counts[MediaTypes.SEASON.value], 4)
        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 5)

        # TMDB has several movies named Infinite, the first result is used
        self.assertEqual(Movie.objects.get(item__title="Infinite").item.media_id, "1")
        self.assertIn(
            "': Episode 7, 8/8/22' information removed by Netflix",
            warnings,
        )
        self.assertIn(
            "No exact match found: 'Twice Upon a Time' (Doctor Who S10)",
            warnings,
        )
        self.assertIn(
            "'dummy entry to not get a result' could not identify movie. "
            "Watched on 4/4/18",
            warnings,
        )

    def test_movie_progress(self):
        """Test completed movies have their progress set."""
        movie = Movie.objects.get(item__title="Meet Joe Black")

        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)

    def test_import_twice(self):
        """Test importing the same file again doesn't duplicate or fail."""
        models = (Movie, TV, Season, Episode)
        expected = [model.objects.count() for model in models]

        for mode, imported in (("new", False), ("overwrite", True)):
            with (
                self.subTest(mode=mode),
                Path(mock_path / "import_netflix.csv").open("rb") as file,
            ):
                imported_counts, _ = netflix.importer(file, self.user, mode)

                self.assertEqual(bool(imported_counts), imported)
                self.assertEqual([model.objects.count() for model in models], expected)

    def test_parse_date(self):
        """Test date parsing."""
        # None input
        self.assertEqual(netflix._parse_date(None), None)
        # unparsable string input
        self.assertEqual(netflix._parse_date("50/52/50"), None)
        # parsable string input
        expected = (
            datetime(2011, 1, 1)
            .astimezone()
            .replace(hour=0, minute=0, second=0, microsecond=0)
        )
        self.assertEqual(netflix._parse_date("1/1/11"), expected)

    def test_completion_status(self):
        """Test season and series completion status."""
        completed = Status.COMPLETED.value
        in_progress = Status.IN_PROGRESS.value

        self.assertEqual(netflix._season_completion_status([], 1), in_progress)
        self.assertEqual(netflix._season_completion_status([1, 1], 2), in_progress)
        self.assertEqual(netflix._season_completion_status([1, 2], 2), completed)

        self.assertEqual(netflix._series_completion_status(1, []), in_progress)
        self.assertEqual(
            netflix._series_completion_status(2, [completed, in_progress]), in_progress
        )
        self.assertEqual(netflix._series_completion_status(1, [completed]), completed)

    def test_invalid_file(self):
        """Test a file that isn't UTF-8 text shows a readable error."""
        with self.assertRaisesMessage(
            MediaImportError, "Invalid file format. Please upload a CSV file."
        ):
            netflix.importer(BytesIO(b"\xff\xfe\x00binary"), self.user, "new")


class ImportNetflixMatching(MockTMDBTestCase):
    """Test matching the Netflix watch history with TMDB."""

    def import_rows(self, *rows):
        """Import the rows of a Netflix watch history."""
        content = "\n".join(["Title,Date", *rows])
        return netflix.importer(BytesIO(content.encode()), self.user, "new")

    def test_titles_from_tmdb(self):
        """Test the shared items get the TMDB titles instead of the CSV ones."""
        self.movies = {1: "The Movie"}
        self.shows = {2: "The Show"}

        self.import_rows(
            '"the movie","1/1/24"',
            '"the show: Season 1: Pilot","1/2/24"',
        )

        self.assertEqual(
            dict(Item.objects.values_list("media_type", "title")),
            {
                MediaTypes.MOVIE.value: "The Movie",
                MediaTypes.TV.value: "The Show",
                MediaTypes.SEASON.value: "The Show",
                MediaTypes.EPISODE.value: "The Show",
            },
        )

    def test_byte_order_mark_is_ignored(self):
        """Test files saved by Excel can be imported."""
        self.movies = {1: "Another Movie", 2: "The Movie"}
        content = codecs.BOM_UTF8 + b"Title,Date\nThe Movie,1/1/24\n"

        netflix.importer(BytesIO(content), self.user, "new")

        self.assertEqual(Movie.objects.get(user=self.user).item.media_id, "2")

    def test_missing_season_tries_next_show(self):
        """Test a show without the season doesn't stop trying the others."""
        self.shows = {1: "The Show", 2: "The Show"}

        def missing_in_first_show(media_id, season_numbers):
            if media_id == "1":
                raise get_provider_error(404)
            return self.tv_with_seasons(media_id, season_numbers)

        self.mock_tv_with_seasons.side_effect = missing_in_first_show

        _, warnings = self.import_rows('"The Show: Season 1: Pilot","1/1/24"')

        self.assertEqual(warnings, "")
        self.assertEqual(TV.objects.get().item.media_id, "2")

    def test_rewatched_episode_counts_once(self):
        """Test watching an episode twice doesn't complete a two episode season."""
        self.shows = {1: "The Show"}

        self.import_rows(
            '"The Show: Season 1: Pilot","1/2/24"',
            '"The Show: Season 1: Pilot","1/1/24"',
        )

        self.assertEqual(Episode.objects.count(), 2)
        self.assertEqual(Season.objects.get().status, Status.IN_PROGRESS.value)
        self.assertEqual(TV.objects.get().status, Status.IN_PROGRESS.value)

    def test_provider_error_adds_warning(self):
        """Test a failed lookup is reported and the other rows are imported."""
        self.movies = {1: "The Movie"}

        def fail_other_movie(media_type, query, page):
            if query == "Other Movie":
                raise get_provider_error(500)
            return self.search(media_type, query, page)

        self.mock_search.side_effect = fail_other_movie

        imported_counts, warnings = self.import_rows(
            '"Other Movie","1/2/24"',
            '"The Movie","1/1/24"',
        )

        self.assertIn("Other Movie", warnings)
        self.assertEqual(imported_counts, {MediaTypes.MOVIE.value: 1})

    def test_movie_and_show_with_same_id(self):
        """Test a movie and a show sharing their TMDB ID are both imported."""
        self.movies = {1: "The Movie"}
        self.shows = {1: "The Show"}

        self.import_rows(
            '"The Movie","1/2/24"',
            '"The Show: Season 1: Pilot","1/1/24"',
        )

        self.assertEqual(Movie.objects.count(), 1)
        self.assertEqual(TV.objects.count(), 1)
        self.assertEqual(Episode.objects.count(), 1)

    def test_ambiguous_movie(self):
        """Test the first movie with the title that was already released is used."""
        self.movies = {1: "The Movie Returns", 2: "The Movie", 3: "The Movie"}
        self.release_years = {1: 2000, 2: 2025, 3: 2010}

        _, warnings = self.import_rows('"The Movie","1/1/24"')

        self.assertEqual(warnings, "")
        self.assertEqual(Movie.objects.get().item.media_id, "3")

    def test_ambiguous_movie_without_same_title(self):
        """Test movies that only contain the title are not imported."""
        self.movies = {1: "The Movie Returns", 2: "The Movie Begins"}

        _, warnings = self.import_rows('"The Movie","1/1/24"')

        self.assertIn("'The Movie' is ambiguous", warnings)
        self.assertFalse(Movie.objects.exists())

    def test_ambiguous_movie_tries_show(self):
        """Test a title with an episode is tried as a show if no movie has it."""
        self.movies = {1: "Making The Show: Pilot", 2: "The Show: Pilot Tour"}
        self.shows = {3: "The Show"}

        self.import_rows('"The Show: Pilot","1/1/24"')

        self.assertFalse(Movie.objects.exists())
        self.assertEqual(Episode.objects.get().item.media_id, "3")

    def test_new_mode_adds_missing_episodes(self):
        """Test a later export only adds the new watches and completes the show."""
        self.shows = {1: "The Show"}
        pilot = '"The Show: Season 1: Pilot","1/1/24"'
        self.import_rows(pilot)
        # other sources know the time of the watch
        Episode.objects.update(
            end_date=datetime(2024, 1, 1, 20, 30, tzinfo=get_current_timezone())
        )

        imported_counts, _ = self.import_rows(
            '"The Show: Season 1: Finale","1/2/24"',
            pilot,
        )

        self.assertEqual(imported_counts, {MediaTypes.EPISODE.value: 1})
        self.assertEqual(Episode.objects.count(), 2)
        self.assertEqual(Season.objects.get().status, Status.COMPLETED.value)
        self.assertEqual(TV.objects.get().status, Status.COMPLETED.value)

    def test_new_mode_reopens_completed_show(self):
        """Test the first watch of an episode reopens a completed show."""
        self.shows = {1: "The Show"}
        self.import_rows('"The Show: Season 1: Pilot","1/1/24"')
        for model in (TV, Season):
            model.objects.update(status=Status.COMPLETED.value)
        self.mock_tv.side_effect = lambda _media_id: {
            "title": "The Show",
            "image": "image.jpg",
            "details": {"seasons": 2},
        }

        imported_counts, _ = self.import_rows('"The Show: Season 2: Pilot","1/2/24"')

        self.assertEqual(
            imported_counts,
            {MediaTypes.SEASON.value: 1, MediaTypes.EPISODE.value: 1},
        )
        self.assertEqual(TV.objects.get().status, Status.IN_PROGRESS.value)
        # the first season got nothing new
        self.assertEqual(
            Season.objects.get(item__season_number=1).status, Status.COMPLETED.value
        )

    def test_new_mode_keeps_dropped_show(self):
        """Test new watches don't change a status set by the user."""
        self.shows = {1: "The Show"}
        self.import_rows('"The Show: Season 1: Pilot","1/1/24"')
        for model in (TV, Season):
            model.objects.update(status=Status.DROPPED.value)

        self.import_rows('"The Show: Season 1: Finale","1/2/24"')

        self.assertEqual(Episode.objects.count(), 2)
        self.assertEqual(Season.objects.get().status, Status.DROPPED.value)
        self.assertEqual(TV.objects.get().status, Status.DROPPED.value)

    def test_new_mode_movies(self):
        """Test planned movies are completed and rewatches are added."""
        self.movies = {1: "The Movie"}
        self.import_rows('"The Movie","1/1/24"')
        Movie.objects.update(
            status=Status.PLANNING.value, progress=0, start_date=None, end_date=None
        )

        self.import_rows('"The Movie","1/2/24"')

        movie = Movie.objects.get()
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)
        self.assertEqual(movie.end_date, netflix._parse_date("1/2/24"))

        self.import_rows('"The Movie","1/2/24"')
        self.assertEqual(Movie.objects.count(), 1)

        self.import_rows('"The Movie","1/3/24"')
        self.assertEqual(Movie.objects.count(), 2)
