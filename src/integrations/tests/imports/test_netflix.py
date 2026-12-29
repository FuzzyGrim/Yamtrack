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


class ImportNetflix(TestCase):
    """Test importing media from Netflix watch history CSV."""

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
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
        self.assertEqual(
            Movie.objects.get(item__title="Infinite").item.media_id, "581726"
        )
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


@patch("app.providers.tmdb.tv_with_seasons")
@patch("app.providers.tmdb.tv")
@patch("app.providers.tmdb.search")
class ImportNetflixMatching(TestCase):
    """Test matching the Netflix watch history with mocked TMDB responses."""

    def setUp(self):
        """Create user and the mocked TMDB data."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.movies = {}
        self.shows = {}
        self.release_years = {}

    def mock_tmdb(self, mock_search, mock_tv, mock_tv_with_seasons):
        """Answer the TMDB calls from the movies and shows of the test."""

        def search(media_type, query, _page):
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

        def tv(media_id):
            return {
                "title": self.shows[int(media_id)],
                "image": "image.jpg",
                "details": {"seasons": 1},
            }

        def tv_with_seasons(_media_id, season_numbers):
            return {
                f"season/{season_number}": {
                    "image": "image.jpg",
                    "details": {"episodes": 2},
                    "episodes": [
                        {"name": "Pilot", "episode_number": 1, "still_path": None},
                        {"name": "Finale", "episode_number": 2, "still_path": None},
                    ],
                }
                for season_number in season_numbers
            }

        mock_search.side_effect = search
        mock_tv.side_effect = tv
        mock_tv_with_seasons.side_effect = tv_with_seasons

    def import_rows(self, *rows):
        """Import the rows of a Netflix watch history."""
        content = "\n".join(["Title,Date", *rows])
        return netflix.importer(BytesIO(content.encode()), self.user, "new")

    def test_titles_from_tmdb(self, *mocks):
        """Test the shared items get the TMDB titles instead of the CSV ones."""
        self.mock_tmdb(*mocks)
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

    def test_missing_season_tries_next_show(self, *mocks):
        """Test a show without the season doesn't stop trying the others."""
        self.mock_tmdb(*mocks)
        self.shows = {1: "The Show", 2: "The Show"}
        mock_tv_with_seasons = mocks[2]
        tv_with_seasons = mock_tv_with_seasons.side_effect

        def missing_in_first_show(media_id, season_numbers):
            if media_id == "1":
                raise get_provider_error(404)
            return tv_with_seasons(media_id, season_numbers)

        mock_tv_with_seasons.side_effect = missing_in_first_show

        _, warnings = self.import_rows('"The Show: Season 1: Pilot","1/1/24"')

        self.assertEqual(warnings, "")
        self.assertEqual(TV.objects.get().item.media_id, "2")

    def test_rewatched_episode_counts_once(self, *mocks):
        """Test watching an episode twice doesn't complete a two episode season."""
        self.mock_tmdb(*mocks)
        self.shows = {1: "The Show"}

        self.import_rows(
            '"The Show: Season 1: Pilot","1/2/24"',
            '"The Show: Season 1: Pilot","1/1/24"',
        )

        self.assertEqual(Episode.objects.count(), 2)
        self.assertEqual(Season.objects.get().status, Status.IN_PROGRESS.value)
        self.assertEqual(TV.objects.get().status, Status.IN_PROGRESS.value)

    def test_provider_error_adds_warning(self, *mocks):
        """Test a failed lookup is reported and the other rows are imported."""
        self.mock_tmdb(*mocks)
        self.movies = {1: "The Movie"}
        mock_search = mocks[0]
        search = mock_search.side_effect

        def fail_other_movie(media_type, query, page):
            if query == "Other Movie":
                raise get_provider_error(500)
            return search(media_type, query, page)

        mock_search.side_effect = fail_other_movie

        imported_counts, warnings = self.import_rows(
            '"Other Movie","1/2/24"',
            '"The Movie","1/1/24"',
        )

        self.assertIn("Other Movie", warnings)
        self.assertEqual(imported_counts, {MediaTypes.MOVIE.value: 1})

    def test_movie_and_show_with_same_id(self, *mocks):
        """Test a movie and a show sharing their TMDB ID are both imported."""
        self.mock_tmdb(*mocks)
        self.movies = {1: "The Movie"}
        self.shows = {1: "The Show"}

        self.import_rows(
            '"The Movie","1/2/24"',
            '"The Show: Season 1: Pilot","1/1/24"',
        )

        self.assertEqual(Movie.objects.count(), 1)
        self.assertEqual(TV.objects.count(), 1)
        self.assertEqual(Episode.objects.count(), 1)

    def test_ambiguous_movie(self, *mocks):
        """Test the first movie with the title that was already released is used."""
        self.mock_tmdb(*mocks)
        self.movies = {1: "The Movie Returns", 2: "The Movie", 3: "The Movie"}
        self.release_years = {1: 2000, 2: 2025, 3: 2010}

        _, warnings = self.import_rows('"The Movie","1/1/24"')

        self.assertEqual(warnings, "")
        self.assertEqual(Movie.objects.get().item.media_id, "3")

    def test_ambiguous_movie_without_same_title(self, *mocks):
        """Test movies that only contain the title are not imported."""
        self.mock_tmdb(*mocks)
        self.movies = {1: "The Movie Returns", 2: "The Movie Begins"}

        _, warnings = self.import_rows('"The Movie","1/1/24"')

        self.assertIn("'The Movie' is ambiguous", warnings)
        self.assertFalse(Movie.objects.exists())

    def test_ambiguous_movie_tries_show(self, *mocks):
        """Test a title with an episode is tried as a show if no movie has it."""
        self.mock_tmdb(*mocks)
        self.movies = {1: "Making The Show: Pilot", 2: "The Show: Pilot Tour"}
        self.shows = {3: "The Show"}

        self.import_rows('"The Show: Pilot","1/1/24"')

        self.assertFalse(Movie.objects.exists())
        self.assertEqual(Episode.objects.get().item.media_id, "3")

    def test_new_mode_adds_missing_episodes(self, *mocks):
        """Test a later export only adds the new watches and completes the show."""
        self.mock_tmdb(*mocks)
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

    def test_new_mode_reopens_completed_show(self, *mocks):
        """Test the first watch of an episode reopens a completed show."""
        self.mock_tmdb(*mocks)
        self.shows = {1: "The Show"}
        self.import_rows('"The Show: Season 1: Pilot","1/1/24"')
        for model in (TV, Season):
            model.objects.update(status=Status.COMPLETED.value)
        mocks[1].side_effect = lambda _media_id: {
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

    def test_new_mode_keeps_dropped_show(self, *mocks):
        """Test new watches don't change a status set by the user."""
        self.mock_tmdb(*mocks)
        self.shows = {1: "The Show"}
        self.import_rows('"The Show: Season 1: Pilot","1/1/24"')
        for model in (TV, Season):
            model.objects.update(status=Status.DROPPED.value)

        self.import_rows('"The Show: Season 1: Finale","1/2/24"')

        self.assertEqual(Episode.objects.count(), 2)
        self.assertEqual(Season.objects.get().status, Status.DROPPED.value)
        self.assertEqual(TV.objects.get().status, Status.DROPPED.value)

    def test_new_mode_movies(self, *mocks):
        """Test planned movies are completed and rewatches are added."""
        self.mock_tmdb(*mocks)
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
