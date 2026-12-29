from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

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
from integrations.imports import (
    imdb,
)

mock_path = Path(__file__).resolve().parent.parent / "mock_data"
app_mock_path = (
    Path(__file__).resolve().parent.parent.parent.parent / "app" / "tests" / "mock_data"
)


class ImportIMDB(TestCase):
    """Test importing media from IMDB CSV."""

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        with Path(mock_path / "import_imdb.csv").open("rb") as file:
            self.import_results = imdb.importer(file, self.user, "new")

    def test_import_imdb_csv(self):
        """Test importing movies and TV shows from IMDB CSV."""
        imported_counts, warnings = self.import_results

        self.assertEqual(imported_counts[MediaTypes.MOVIE.value], 5)
        self.assertEqual(imported_counts[MediaTypes.TV.value], 2)

        self.assertIn(
            "The Last of Us: Unsupported title type 'Video Game' - skipped",
            warnings,
        )

        movie_1 = Movie.objects.get(item__title="The Shawshank Redemption")
        self.assertEqual(movie_1.score, 9)
        self.assertEqual(movie_1.status, Status.COMPLETED.value)
        self.assertEqual(movie_1.progress, 1)
        self.assertEqual(
            movie_1.end_date,
            datetime(2025, 2, 3, tzinfo=timezone.get_current_timezone()),
        )

        game_of_thrones = TV.objects.get(item__title="Game of Thrones")
        self.assertEqual(game_of_thrones.status, Status.PLANNING.value)

    def test_extract_imdb_id(self):
        """Test IMDB ID extraction and formatting."""
        importer_instance = imdb.IMDBImporter(None, self.user, "new")

        self.assertEqual(
            importer_instance._extract_imdb_id({"Const": "tt0111161"}),
            "tt0111161",
        )
        self.assertEqual(
            importer_instance._extract_imdb_id({"Const": "0111161"}),
            "tt0111161",
        )
        self.assertIsNone(importer_instance._extract_imdb_id({"Const": ""}))
        self.assertIsNone(importer_instance._extract_imdb_id({"Const": "invalid"}))

    def test_parse_rating(self):
        """Test rating parsing."""
        importer_instance = imdb.IMDBImporter(None, self.user, "new")

        # Valid ratings
        self.assertEqual(importer_instance._parse_rating("8.5"), 8.5)
        self.assertEqual(importer_instance._parse_rating("10"), 10.0)
        self.assertEqual(importer_instance._parse_rating("1"), 1.0)

        self.assertIsNone(importer_instance._parse_rating(""))
        self.assertIsNone(importer_instance._parse_rating("invalid"))
        self.assertIsNone(importer_instance._parse_rating("11"))
        self.assertIsNone(importer_instance._parse_rating("0"))

    def test_parse_date_rated(self):
        """Test date parsing."""
        importer_instance = imdb.IMDBImporter(None, self.user, "new")

        # Valid date
        parsed_date = importer_instance._parse_date("2023-01-15")
        self.assertEqual(parsed_date.date(), datetime(2023, 1, 15, tzinfo=UTC).date())

        self.assertIsNone(importer_instance._parse_date(""))
        self.assertIsNone(importer_instance._parse_date("invalid-date"))

    def test_is_supported_type(self):
        """Test title type support checking."""
        importer_instance = imdb.IMDBImporter(None, self.user, "new")
        type_tests = {
            ("Movie", True),
            ("TV Series", True),
            ("Short", True),
            ("TV Mini Series", True),
            ("TV Movie", True),
            ("TV Special", True),
            ("Video", True),
            ("TV Episode", False),
            ("TV Short", False),
            ("Video Game", False),
            ("Music Video", False),
            ("Podcast Series", False),
            ("Podcast Episode", False),
        }

        for media_type, result in type_tests:
            self.assertEqual(importer_instance._is_supported_type(media_type), result)

    @patch("app.providers.tmdb.find")
    def test_lookup_in_tmdb_not_found(self, mock_tmdb_find):
        """Test TMDB lookup when no results are found."""
        mock_tmdb_find.return_value = {}

        importer_instance = imdb.IMDBImporter(None, self.user, "new")
        result = importer_instance._lookup_in_tmdb("tt9999999", "movie")

        self.assertIsNone(result)

    def test_duplicate_handling(self):
        """Test handling of duplicate IMDB entries that map to same TMDB ID."""
        imported_counts, warnings = self.import_results

        # There are six movies in the test CSV, one of them is a duplicate
        # The test CSV file contains a duplicate of The Dark Knight
        self.assertEqual(imported_counts.get(MediaTypes.MOVIE.value, 0), 5)

        self.assertIn("They were matched to the same TMDB ID 155", warnings)


class ImportIMDBExistingMedia(TestCase):
    """Base for tests that import one row into a library that already has media."""

    MODE = None
    HEADER = "Const,Title,Title Type,Created,Modified,Your Rating,Date Rated\n"

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

    def create_media(self, model, media_type, **kwargs):
        """Create existing media without triggering save side effects."""
        item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=media_type,
            title="Title",
            image="https://example.com/image.jpg",
        )
        model.objects.bulk_create([model(item=item, user=self.user, **kwargs)])

    def run_import(self, title_type, rating):
        """Run an IMDB import with one row."""
        csv = self.HEADER + (
            f"tt0000001,Title,{title_type},2025-01-01,2025-01-02,{rating},2025-02-03\n"
        )
        result = {
            "id": 1,
            "title": "Title",
            "name": "Title",
            "poster_path": "/poster.jpg",
        }
        with patch(
            "app.providers.tmdb.find",
            return_value={"movie_results": [result], "tv_results": [result]},
        ):
            return imdb.importer(BytesIO(csv.encode()), self.user, self.MODE)


class ImportIMDBNewMode(ImportIMDBExistingMedia):
    """Test that "new" mode only imports what is missing from Yamtrack."""

    MODE = "new"

    def test_rated_planned_movie_is_completed(self):
        """A planned movie rated on IMDB gets the score and is completed."""
        self.create_media(Movie, MediaTypes.MOVIE.value, status=Status.PLANNING.value)

        imported_counts, _ = self.run_import("Movie", 8)

        movie = Movie.objects.get(user=self.user)
        self.assertEqual(imported_counts, {})
        self.assertEqual(movie.score, 8)
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)
        self.assertEqual(
            movie.end_date,
            datetime(2025, 2, 3, tzinfo=timezone.get_current_timezone()),
        )

    def test_existing_score_is_kept(self):
        """The score tracked in Yamtrack is not overwritten."""
        self.create_media(
            Movie,
            MediaTypes.MOVIE.value,
            status=Status.COMPLETED.value,
            progress=1,
            score=6,
        )

        self.run_import("Movie", 8)

        movie = Movie.objects.get(user=self.user)
        self.assertEqual(movie.score, 6)
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 1)

    def test_rated_show_only_gets_score(self):
        """A rated show gets the score but its status is left untouched."""
        self.create_media(TV, MediaTypes.TV.value, status=Status.IN_PROGRESS.value)

        self.run_import("TV Series", 9)

        tv = TV.objects.get(user=self.user)
        self.assertEqual(tv.score, 9)
        self.assertEqual(tv.status, Status.IN_PROGRESS.value)


class ImportIMDBOverwriteMode(ImportIMDBExistingMedia):
    """Test that "overwrite" mode keeps what an IMDB file doesn't have."""

    MODE = "overwrite"

    def create_show(self, **kwargs):
        """Create an existing show with one watched episode."""
        self.create_media(TV, MediaTypes.TV.value, notes="With Ben", **kwargs)
        item = {"media_id": "1", "source": Sources.TMDB.value, "season_number": 1}
        season = Season(
            item=Item.objects.create(media_type=MediaTypes.SEASON.value, **item),
            user=self.user,
            related_tv=TV.objects.get(user=self.user),
            status=Status.IN_PROGRESS.value,
        )
        Season.objects.bulk_create([season])
        episode = Episode(
            item=Item.objects.create(
                media_type=MediaTypes.EPISODE.value, episode_number=1, **item
            ),
            related_season=Season.objects.get(user=self.user),
            end_date=datetime(2024, 1, 1, tzinfo=UTC),
        )
        Episode.objects.bulk_create([episode])

    def assert_show(self, status, score):
        """Check the show, and that its notes and watched episode are kept."""
        tv = TV.objects.get(user=self.user)
        self.assertEqual(tv.status, status)
        self.assertEqual(tv.score, score)
        self.assertEqual(tv.notes, "With Ben")
        episode = Episode.objects.get(related_season__related_tv=tv)
        self.assertEqual(episode.end_date, datetime(2024, 1, 1, tzinfo=UTC))

    def test_rated_show_keeps_episodes(self):
        """A rated show gets the new score and keeps its status and episodes."""
        self.create_show(status=Status.IN_PROGRESS.value, score=6)

        imported_counts, _ = self.run_import("TV Series", 9)

        self.assertEqual(imported_counts, {MediaTypes.TV.value: 1})
        self.assert_show(Status.IN_PROGRESS.value, 9)
        self.assertEqual(TV.history.count(), 1)

    def test_show_with_same_score_is_not_changed(self):
        """A show that already has the score of the file gets no history record."""
        self.create_show(status=Status.COMPLETED.value, score=9)

        imported_counts, _ = self.run_import("TV Series", 9)

        self.assertEqual(imported_counts, {})
        self.assert_show(Status.COMPLETED.value, 9)
        self.assertEqual(TV.history.count(), 0)

    def test_watchlist_show_is_not_reset(self):
        """A show without a rating in the file is left untouched."""
        self.create_show(status=Status.IN_PROGRESS.value, score=6)

        self.run_import("TV Series", "")

        self.assert_show(Status.IN_PROGRESS.value, 6)

    def test_rated_planned_show_is_completed(self):
        """A planned show rated on IMDB is completed, like in a fresh import."""
        self.create_media(TV, MediaTypes.TV.value, status=Status.PLANNING.value)

        self.run_import("TV Series", 9)

        tv = TV.objects.get(user=self.user)
        self.assertEqual(tv.score, 9)
        self.assertEqual(tv.status, Status.COMPLETED.value)

    def test_movie_is_replaced(self):
        """A movie gets the values of the file."""
        self.create_media(
            Movie,
            MediaTypes.MOVIE.value,
            status=Status.COMPLETED.value,
            progress=1,
            score=6,
        )

        imported_counts, _ = self.run_import("Movie", 8)

        self.assertEqual(imported_counts, {MediaTypes.MOVIE.value: 1})
        self.assertEqual(Movie.objects.get(user=self.user).score, 8)
