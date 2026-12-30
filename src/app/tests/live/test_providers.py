"""Check that the real providers still return the data Yamtrack needs.

These tests use the network, so they only run with `LIVE_PROVIDER_TESTS=True`.
They only check data that is unlikely to change.
"""

import time
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase

from app.models import MediaTypes, Sources
from app.providers import services, tvdb
from events.calendar.tv import get_tvmaze_response
from integrations.webhooks import anime_mappings

MAX_RATE_LIMIT_WAIT = 60

real_sleep = time.sleep


def limited_sleep(seconds):
    """Fail instead of waiting for a rate limit that takes too long to reset."""
    if seconds > MAX_RATE_LIMIT_WAIT:
        msg = f"Rate limited for {seconds} seconds"
        raise AssertionError(msg)
    real_sleep(seconds)


@skipUnless(settings.LIVE_PROVIDER_TESTS, "LIVE_PROVIDER_TESTS is not enabled")
class LiveProviderTests(SimpleTestCase):
    """Test the search and the details of every provider."""

    def setUp(self):
        """Make sure the data comes from the providers."""
        cache.clear()
        sleep_patch = patch("app.providers.services.time.sleep", limited_sleep)
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def check_search(self, source, media_type, query):
        """Check a search returns complete results."""
        response = services.search(media_type, query, 1, source.value)

        self.assertGreater(response["total_results"], 0)
        self.assertTrue(response["results"])
        for result in response["results"]:
            self.assertTrue(result["media_id"])
            self.assertTrue(result["title"])
            self.assertTrue(result["image"])
            self.assertEqual(result["source"], source.value)
            self.assertEqual(result["media_type"], media_type)

    def check_metadata(self, source, media_type, media_id, title):
        """Check the details of a media, and return them."""
        metadata = services.get_media_metadata(media_type, media_id, source.value)

        self.assertEqual(str(metadata["media_id"]), media_id)
        self.assertEqual(metadata["source"], source.value)
        self.assertEqual(metadata["media_type"], media_type)
        self.assertEqual(metadata["title"], title)
        self.assertNotEqual(metadata["image"], settings.IMG_NONE)
        self.assertTrue(metadata["synopsis"])
        return metadata

    def test_tmdb_movie(self):
        """Test movies from TMDB."""
        self.check_search(Sources.TMDB, MediaTypes.MOVIE.value, "The Matrix")
        metadata = self.check_metadata(
            Sources.TMDB,
            MediaTypes.MOVIE.value,
            "603",
            "The Matrix",
        )
        self.assertTrue(metadata["details"]["release_date"])

    def test_tmdb_tv(self):
        """Test TV shows and seasons from TMDB."""
        self.check_search(Sources.TMDB, MediaTypes.TV.value, "Breaking Bad")
        self.check_metadata(
            Sources.TMDB,
            MediaTypes.TV.value,
            "1396",
            "Breaking Bad",
        )

        season = services.get_media_metadata(
            MediaTypes.SEASON.value,
            "1396",
            Sources.TMDB.value,
            [1],
        )
        self.assertEqual(len(season["episodes"]), 7)
        self.assertEqual(season["episodes"][0]["air_date"], "2008-01-20")

    def test_mal(self):
        """Test anime and manga from MyAnimeList."""
        self.check_search(Sources.MAL, MediaTypes.ANIME.value, "Cowboy Bebop")
        anime = self.check_metadata(
            Sources.MAL,
            MediaTypes.ANIME.value,
            "1",
            "Cowboy Bebop",
        )
        self.assertEqual(anime["max_progress"], 26)
        self.check_metadata(Sources.MAL, MediaTypes.MANGA.value, "1", "Monster")

    def test_anilist(self):
        """Test anime and manga from AniList."""
        self.check_search(Sources.ANILIST, MediaTypes.MANGA.value, "Berserk")
        anime = self.check_metadata(
            Sources.ANILIST,
            MediaTypes.ANIME.value,
            "1",
            "Cowboy Bebop",
        )
        self.assertEqual(anime["max_progress"], 26)

    def test_mangaupdates(self):
        """Test manga from MangaUpdates."""
        self.check_search(Sources.MANGAUPDATES, MediaTypes.MANGA.value, "Monster")
        self.check_metadata(
            Sources.MANGAUPDATES,
            MediaTypes.MANGA.value,
            "72274276213",
            "Monster",
        )

    def test_igdb(self):
        """Test games from IGDB."""
        self.check_search(Sources.IGDB, MediaTypes.GAME.value, "The Witcher 3")
        self.check_metadata(
            Sources.IGDB,
            MediaTypes.GAME.value,
            "1942",
            "The Witcher 3: Wild Hunt",
        )

    def test_openlibrary(self):
        """Test books from Open Library."""
        self.check_search(
            Sources.OPENLIBRARY,
            MediaTypes.BOOK.value,
            "The Name of the Wind",
        )
        self.check_metadata(
            Sources.OPENLIBRARY,
            MediaTypes.BOOK.value,
            "OL21733390M",
            "Nineteen Eighty-Four",
        )

    def test_hardcover(self):
        """Test books from Hardcover."""
        self.check_search(Sources.HARDCOVER, MediaTypes.BOOK.value, "1984")
        metadata = self.check_metadata(
            Sources.HARDCOVER,
            MediaTypes.BOOK.value,
            "377193",
            "The Great Gatsby",
        )
        self.assertEqual(metadata["details"]["author"], "F. Scott Fitzgerald")

    def test_comicvine(self):
        """Test comics from Comic Vine."""
        self.check_search(Sources.COMICVINE, MediaTypes.COMIC.value, "Batman")
        self.check_metadata(
            Sources.COMICVINE,
            MediaTypes.COMIC.value,
            "155969",
            "Ultimate Spider-Man",
        )

    def test_bgg(self):
        """Test board games from BoardGameGeek."""
        self.check_search(Sources.BGG, MediaTypes.BOARDGAME.value, "Catan")
        self.check_metadata(Sources.BGG, MediaTypes.BOARDGAME.value, "13", "Catan")

    def test_tvdb(self):
        """Test the IDs used by the webhooks from TVDB."""
        episode = tvdb.episode("349232")
        self.assertEqual(str(episode["series_id"]), "81189")
        self.assertEqual(tvdb.series_tmdb_id("81189"), "1396")

    def test_tvmaze(self):
        """Test the episode air times used by the calendar from TVMaze."""
        response = get_tvmaze_response("81189")
        episodes = response["_embedded"]["episodes"]
        self.assertTrue(episodes[0]["airstamp"].startswith("2008-01-21"))

    def test_anibridge(self):
        """Test the anime mappings used by the webhooks from AniBridge."""
        mapping_data = anime_mappings.fetch_mapping_data()
        self.assertEqual(
            anime_mappings.get_mal_id_from_anidb(mapping_data, 23, 1),
            (1, 1),
        )
