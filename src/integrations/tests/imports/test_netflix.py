from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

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

        self.assertEqual(imported_counts[MediaTypes.MOVIE.value], 2)
        self.assertEqual(imported_counts[MediaTypes.TV.value], 3)
        self.assertEqual(imported_counts[MediaTypes.SEASON.value], 4)
        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 5)

        self.assertIn(
            "'Infinite' is ambiguous, multiple movies found. Watched 10/10/24",
            warnings,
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

    def test_series_completion_status(self):
        """Test series completion status."""
        # in progress tests
        self.assertEqual(
            netflix._series_completion_status(1, []), Status.IN_PROGRESS.value
        )
        self.assertEqual(
            netflix._series_completion_status(
                1, [{"number_of_episodes": 1, "watched_episodes": []}]
            ),
            Status.IN_PROGRESS.value,
        )
        # completed test
        self.assertEqual(
            netflix._series_completion_status(
                1,
                [
                    {
                        "number_of_episodes": 1,
                        "watched_episodes": [{"episode_number": 1}],
                    }
                ],
            ),
            Status.COMPLETED.value,
        )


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

    def mock_tmdb(self, mock_search, mock_tv, mock_tv_with_seasons):
        """Answer the TMDB calls from the movies and shows of the test."""

        def search(media_type, query, _page):
            media = self.movies if media_type == MediaTypes.MOVIE.value else self.shows
            return {
                "results": [
                    {"media_id": media_id, "title": title, "image": "image.jpg"}
                    for media_id, title in media.items()
                    if title.lower() == query.lower()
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
