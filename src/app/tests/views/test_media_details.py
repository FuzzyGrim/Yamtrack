from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from app import config
from app.models import (
    Item,
    MediaTypes,
    Movie,
    Sources,
    Status,
)


class MediaDetailsViewTests(TestCase):
    """Test the media details views."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

    @override_settings(OMDB_API="test_omdb_key", ROTTEN_TOMATOES=True)
    @patch("app.providers.services.get_media_metadata")
    def test_media_details_loads_critic_scores(self, mock_get_metadata):
        """Test that the details page loads the critic scores after rendering."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
        }

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'hx-get="'
            + reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.MOVIE.value, "238"],
            )
            + '"',
        )
        self.assertContains(response, "CRITIC SCORES")
        # nothing is fetched while rendering the page
        self.assertNotContains(response, "TOMATOMETER")

        # media types without critic scores have no placeholder
        mock_get_metadata.return_value["media_type"] = MediaTypes.GAME.value
        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.IGDB.value,
                    "media_type": MediaTypes.GAME.value,
                    "media_id": "1",
                    "title": "test-game",
                },
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "CRITIC SCORES")

    @override_settings(OMDB_API="test_omdb_key", ROTTEN_TOMATOES=True)
    @patch("app.providers.rottentomatoes.media_scores")
    @patch("app.providers.omdb.ratings")
    @patch("app.providers.services.get_media_metadata")
    def test_critic_scores(self, mock_get_metadata, mock_ratings, mock_rt_scores):
        """Test the critic score cards loaded into the details page."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "imdb_id": "tt0000238",
        }
        mock_ratings.return_value = {
            "rotten_tomatoes": {"value": "83", "suffix": "%"},
            "imdb": {"value": "7.6", "suffix": "/10", "votes": "228,380"},
            "metacritic": {"value": "68", "suffix": "/100"},
        }
        mock_rt_scores.return_value = {
            "title": "Test Movie: The Sequel",
            "url": "https://www.rottentomatoes.com/m/test_movie_the_sequel",
            "year": "2023",
            "exact": False,
            "tomatometer": {"value": "85", "suffix": "%", "reviews": 250},
            "popcornmeter": {"value": "91", "suffix": "%", "count": "5,000+ Ratings"},
        }

        response = self.client.get(
            reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.MOVIE.value, "238"],
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/components/critic_scores.html")
        mock_ratings.assert_called_once_with("tt0000238")
        mock_rt_scores.assert_called_once_with(mock_get_metadata.return_value)
        self.assertContains(response, "IMDB SCORE")
        self.assertContains(response, "228,380 votes")
        self.assertContains(response, "METASCORE")
        self.assertContains(response, ">68<")
        # scraped scores are preferred over the OMDb Tomatometer
        self.assertContains(response, "TOMATOMETER")
        self.assertContains(response, ">85<")
        self.assertNotContains(response, ">83<")
        self.assertContains(response, "POPCORNMETER")
        self.assertContains(response, ">91<")
        # a non-exact title match shows the matched title, linked to its page
        self.assertContains(response, "Test Movie: The Sequel")
        self.assertContains(response, mock_rt_scores.return_value["url"])
        self.assertNotContains(response, "250 reviews")

    @override_settings(OMDB_API="test_omdb_key", ROTTEN_TOMATOES=True)
    @patch("app.providers.rottentomatoes.media_scores")
    @patch("app.providers.omdb.ratings")
    @patch("app.providers.services.get_media_metadata")
    def test_critic_scores_omdb_tomatometer_fallback(
        self, mock_get_metadata, mock_ratings, mock_rt_scores
    ):
        """Test that the OMDb Tomatometer is used without a Rotten Tomatoes match."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "imdb_id": "tt0000238",
        }
        mock_ratings.return_value = {"rotten_tomatoes": {"value": "83", "suffix": "%"}}
        mock_rt_scores.return_value = {}

        response = self.client.get(
            reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.MOVIE.value, "238"],
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TOMATOMETER")
        self.assertContains(response, ">83<")
        self.assertNotContains(response, "POPCORNMETER")

    @patch("app.providers.rottentomatoes.media_scores")
    @patch("app.providers.omdb.ratings")
    @patch("app.providers.services.get_media_metadata")
    def test_critic_scores_empty(self, mock_get_metadata, mock_ratings, mock_rt_scores):
        """Test that no cards are returned without scores, removing the placeholder."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
        }
        mock_ratings.return_value = {}
        mock_rt_scores.return_value = {}

        response = self.client.get(
            reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.MOVIE.value, "238"],
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.strip(), b"")

    @patch("app.providers.rottentomatoes.season_scores")
    @patch("app.providers.services.get_media_metadata")
    def test_critic_scores_season(self, mock_get_metadata, mock_season_scores):
        """Test the critic score cards for a season."""
        tv_metadata = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "season/2": {"title": "Season 2", "episodes": []},
        }
        mock_get_metadata.return_value = tv_metadata
        mock_season_scores.return_value = {
            "title": "Test TV Show",
            "url": "https://www.rottentomatoes.com/tv/test_tv_show/s02",
            "year": None,
            "season": 2,
            "exact": True,
            "tomatometer": {"value": "97", "suffix": "%", "reviews": 99},
            "popcornmeter": {"value": "98", "suffix": "%", "count": "5,000+ Ratings"},
        }

        response = self.client.get(
            reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.SEASON.value, "1668", 2],
            ),
        )

        self.assertEqual(response.status_code, 200)
        mock_get_metadata.assert_called_once_with(
            "tv_with_seasons", "1668", Sources.TMDB.value, [2]
        )
        mock_season_scores.assert_called_once_with(tv_metadata, 2)
        self.assertContains(response, "TOMATOMETER")
        self.assertContains(response, ">97<")
        self.assertContains(response, "POPCORNMETER")
        self.assertContains(response, ">98<")
        self.assertContains(response, "5,000+ Ratings")
        self.assertContains(response, "99 reviews")
        self.assertContains(response, "Test TV Show Season 2 on Rotten Tomatoes")

    def test_critic_scores_season_without_number(self):
        """Test that a season needs a season number."""
        response = self.client.get(
            reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.SEASON.value, "1668"],
            ),
        )

        self.assertEqual(response.status_code, 404)

    @override_settings(OMDB_API="test_omdb_key", ROTTEN_TOMATOES=False)
    @patch("app.providers.omdb.ratings")
    @patch("app.providers.services.get_media_metadata")
    def test_critic_scores_rotten_tomatoes_disabled(
        self, mock_get_metadata, mock_ratings
    ):
        """Test that disabling Rotten Tomatoes also hides OMDb's Tomatometer."""
        mock_get_metadata.return_value = {
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "imdb_id": "tt0000238",
        }
        mock_ratings.return_value = {"rotten_tomatoes": {"value": "83", "suffix": "%"}}

        response = self.client.get(
            reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.MOVIE.value, "238"],
            ),
        )

        self.assertNotContains(response, "TOMATOMETER")

    @override_settings(OMDB_API="", ROTTEN_TOMATOES=False)
    @patch("app.providers.services.get_media_metadata")
    def test_media_details_without_critic_score_sources(self, mock_get_metadata):
        """Test that there is no placeholder when no source is enabled."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
        }

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertNotContains(response, "CRITIC SCORES")

    @patch("app.providers.services.get_media_metadata")
    def test_media_details_view(self, mock_get_metadata):
        """Test the media details view."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/media_details.html")

        self.assertIn("media", response.context)
        self.assertEqual(response.context["media"]["title"], "Test Movie")

        mock_get_metadata.assert_called_once_with(
            MediaTypes.MOVIE.value,
            "238",
            Sources.TMDB.value,
        )

    def test_anilist_media_details_view(self):
        """Test the media details view for an anime from AniList."""
        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.ANILIST.value,
                    "media_type": MediaTypes.ANIME.value,
                    "media_id": "1",
                    "title": "cowboy-bebop",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["media"]["title"], "Cowboy Bebop")
        self.assertContains(response, "https://anilist.co/anime/1")
        self.assertContains(response, "https://myanimelist.net/anime/1")
        self.assertContains(response, "Related Manga")

    @override_settings(OMDB_API="test_omdb_key", ROTTEN_TOMATOES=True)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_season_details_view(self, mock_process_episodes, mock_get_metadata):
        """Test the season details view."""
        self.user.obfuscate_unseen_episodes = True
        self.user.save(update_fields=["obfuscate_unseen_episodes"])

        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "season/1": {
                "title": "Season 1",
                "media_id": "1668",
                "media_type": MediaTypes.SEASON.value,
                "source": Sources.TMDB.value,
                "image": "http://example.com/season.jpg",
                "episodes": [],
            },
        }

        mock_process_episodes.return_value = [
            {
                "media_id": "1668",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.EPISODE.value,
                "season_number": 1,
                "episode_number": 1,
                "title": "Episode 1",
                "name": "Episode 1",
                "air_date": "2023-01-01",
                "watched": False,
                "score": 7.9,
                "score_count": 1200,
            },
        ]

        response = self.client.get(
            reverse(
                "season_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                    "season_number": 1,
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/media_details.html")

        self.assertIn("media", response.context)
        self.assertEqual(response.context["media"]["title"], "Season 1")
        self.assertEqual(len(response.context["media"]["episodes"]), 1)
        self.assertContains(response, "line-clamp-1 blur cursor-pointer")
        self.assertContains(response, "inline-flex items-center blur cursor-pointer")
        self.assertContains(
            response,
            'hx-get="'
            + reverse(
                "critic_scores",
                args=[Sources.TMDB.value, MediaTypes.SEASON.value, "1668", 1],
            )
            + '"',
        )

        mock_get_metadata.assert_called_once_with(
            "tv_with_seasons",
            "1668",
            Sources.TMDB.value,
            [1],
        )

    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_season_details_shows_provider_episode_score(
        self, mock_process_episodes, mock_get_metadata
    ):
        """The provider score is shown when it has more than one vote."""
        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "season/1": {
                "title": "Season 1",
                "media_id": "1668",
                "media_type": MediaTypes.SEASON.value,
                "source": Sources.TMDB.value,
                "image": "http://example.com/season.jpg",
                "episodes": [],
            },
        }

        mock_process_episodes.return_value = [
            {
                "media_id": "1668",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.EPISODE.value,
                "season_number": 1,
                "episode_number": 1,
                "title": "Episode 1",
                "name": "Episode 1",
                "air_date": "2023-01-01",
                "score": 7.9,
                "score_count": 2,
                "history": [],
            },
            {
                "media_id": "1668",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.EPISODE.value,
                "season_number": 1,
                "episode_number": 2,
                "title": "Episode 2",
                "air_date": "2023-01-08",
                "score": 9.9,
                "score_count": 1,
                "history": [],
            },
        ]

        response = self.client.get(
            reverse(
                "season_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                    "season_number": 1,
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertRegex(content, r'title="2 votes">\s*TMDB\s*<svg')
        self.assertRegex(content, r"</svg>\s*7\.9\s*</span>")
        # a single vote is not meaningful
        self.assertNotRegex(content, r"</svg>\s*9\.9\s*</span>")
        self.assertNotIn("inline-flex items-center blur", content)

    @patch("app.providers.services.get_media_metadata")
    def test_untracked_season_card_shows_episode_count(self, mock_get_metadata):
        """An untracked season card shows its episode count in the progress badge."""
        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "related": {
                "seasons": [
                    {
                        "media_id": "1668",
                        "source": Sources.TMDB.value,
                        "media_type": MediaTypes.SEASON.value,
                        "title": "Test TV Show",
                        "season_title": "Season 1",
                        "season_number": 1,
                        "image": "http://example.com/season.jpg",
                        "max_progress": 24,
                    },
                ],
            },
        }

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.TV.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                },
            ),
        )

        self.assertContains(
            response,
            '<span class="text-sm text-white">0 / 24</span>',
            html=True,
        )

    @patch("app.providers.services.get_media_metadata")
    def test_media_details_refreshes_missing_item_image(self, mock_get_metadata):
        """Item.image is updated when missing and live metadata has one."""
        live_image = "http://example.com/fresh.jpg"
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": live_image,
            "max_progress": 1,
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }

        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image=settings.IMG_NONE,
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.image, live_image)

    @patch("app.providers.services.get_media_metadata")
    def test_media_details_keeps_existing_item_image(self, mock_get_metadata):
        """Item.image is left alone when already set."""
        existing_image = "http://example.com/stored.jpg"
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/fresh.jpg",
            "max_progress": 1,
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }

        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image=existing_image,
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.image, existing_image)

    def _get_tracked_movie_details(self, mock_get_metadata, status):
        """Return the details page of a movie tracked with the given status."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
            "max_progress": 1,
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }
        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/image.jpg",
        )
        Movie.objects.create(item=item, user=self.user, status=status)

        return self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

    @patch("app.providers.services.get_media_metadata")
    def test_track_button_uses_status_color(self, mock_get_metadata):
        """The track button is filled with the status color of the tracked media."""
        response = self._get_tracked_movie_details(
            mock_get_metadata,
            Status.PAUSED.value,
        )

        # main button and "more tracking options" button
        self.assertContains(
            response,
            config.get_status_button_color(Status.PAUSED.value),
            count=2,
        )
        self.assertNotContains(
            response,
            config.get_status_button_color(Status.IN_PROGRESS.value),
        )

    @patch("app.providers.services.get_media_metadata")
    def test_track_button_color_ignores_progress_bar_setting(self, mock_get_metadata):
        """The track button uses the status color with the progress bar off."""
        self.user.progress_bar = False
        self.user.save(update_fields=["progress_bar"])

        response = self._get_tracked_movie_details(
            mock_get_metadata,
            Status.PAUSED.value,
        )

        self.assertContains(
            response,
            config.get_status_button_color(Status.PAUSED.value),
            count=2,
        )

    @patch("app.providers.services.get_media_metadata")
    def test_track_button_has_no_progress_bar(self, mock_get_metadata):
        """The track button does not render a progress bar."""
        response = self._get_tracked_movie_details(
            mock_get_metadata,
            Status.IN_PROGRESS.value,
        )

        self.assertNotContains(response, "h-1.25")
