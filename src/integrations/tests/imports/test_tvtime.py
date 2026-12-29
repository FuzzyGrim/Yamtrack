import io
import zipfile
from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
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
from app.providers import services
from integrations import tasks
from integrations.imports import tvtime
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError
from integrations.imports.tvtime import TVTimeImporter
from lists.models import CustomList, CustomListItem


def build_zip(files):
    """Return an in-memory zip file containing the given {name: rows} CSVs."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    buffer.seek(0)
    return buffer


SHOW_DATA = (
    "tv_show_name,user_id,tv_show_id,is_followed,is_favorited,nb_episodes_seen\n"
    "Test Show,1,111,1,0,2\n"
    "Planned Show,1,222,1,0,0\n"
)

TRACKING_V2 = (
    "gsi,s_id,ep_id,season_number,key,user_id,created_at,episode_id,series_name,"
    "episode_number\n"
    "watch-episode-1,111,1001,1,k1,1,2021-01-01 10:00:00,1001,Test Show,1\n"
    "watch-episode-2,111,1002,1,k2,1,2021-01-02 10:00:00,1002,Test Show,2\n"
    # duplicate (rewatch) of episode 1 with a later date, should be deduped
    "watch-episode-3,111,1001,1,k3,1,2021-03-01 10:00:00,1001,Test Show,1\n"
)


def tv_metadata_side_effect(media_type, _, __, ___=None, *, warn=True):  # noqa: ARG001
    """Return fake TMDB metadata for the importer."""
    if media_type == MediaTypes.TV.value:
        return {
            "title": "Test Show",
            "image": "tv.jpg",
            "last_episode_season": 1,
            "max_progress": 2,
        }
    if media_type == MediaTypes.SEASON.value:
        return {
            "title": "Season 1",
            "image": "season.jpg",
            "max_progress": 2,
            "episodes": [
                {"episode_number": 1, "still_path": "/1.jpg"},
                {"episode_number": 2, "still_path": "/2.jpg"},
            ],
        }
    return None


class ImportTVTime(TestCase):
    """Test importing media from a TV Time export."""

    def setUp(self):
        """Create user for the tests."""
        credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**credentials)

    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_full_import_flow(self, mock_get_metadata, mock_map_series):
        """Test importing watched episodes and a watchlist entry."""
        mock_get_metadata.side_effect = tv_metadata_side_effect
        mock_map_series.side_effect = lambda series_id, _: {
            "111": "500",
            "222": "600",
        }.get(series_id)

        zip_file = build_zip(
            {
                "user_tv_show_data.csv": SHOW_DATA,
                "tracking-prod-records-v2.csv": TRACKING_V2,
            },
        )

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        # 1 watched show + 1 planning show
        self.assertEqual(imported_counts[MediaTypes.TV.value], 2)
        self.assertEqual(imported_counts[MediaTypes.SEASON.value], 1)
        # rewatch of episode 1 deduped -> 2 episodes
        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 2)

        watched = TV.objects.get(item__media_id="500")
        self.assertEqual(watched.status, Status.COMPLETED.value)

        planned = TV.objects.get(item__media_id="600")
        self.assertEqual(planned.status, Status.PLANNING.value)

        season = Season.objects.get(item__media_id="500")
        self.assertEqual(season.status, Status.COMPLETED.value)
        self.assertEqual(Episode.objects.filter(related_season=season).count(), 2)

    @patch("integrations.imports.tvtime.TVTimeImporter._find_episode")
    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_duplicate_tvdb_series_collapse(
        self,
        mock_get_metadata,
        mock_map_series,
        mock_find_episode,
    ):
        """Two TheTVDB series that resolve to the same TMDB show merge into one."""
        mock_get_metadata.side_effect = tv_metadata_side_effect
        mock_find_episode.return_value = None
        # Both TheTVDB ids resolve to the same TMDB show.
        mock_map_series.side_effect = lambda *_: "500"

        show_data = (
            "tv_show_name,user_id,tv_show_id,is_followed,is_favorited,nb_episodes_seen\n"
            "Dup A,1,111,1,0,1\n"
            "Dup B,1,112,1,0,1\n"
        )
        tracking = (
            "gsi,s_id,ep_id,season_number,key,user_id,created_at,episode_id,"
            "series_name,episode_number\n"
            "watch-episode-1,111,1001,1,k1,1,2021-01-01 10:00:00,1001,Dup A,1\n"
            "watch-episode-2,112,1002,1,k2,1,2021-01-02 10:00:00,1002,Dup B,2\n"
        )
        zip_file = build_zip(
            {
                "user_tv_show_data.csv": show_data,
                "tracking-prod-records-v2.csv": tracking,
            },
        )

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        # One merged show and season, both episodes attached.
        self.assertEqual(imported_counts[MediaTypes.TV.value], 1)
        self.assertEqual(imported_counts[MediaTypes.SEASON.value], 1)
        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 2)
        self.assertEqual(TV.objects.filter(item__media_id="500").count(), 1)

    @patch("integrations.imports.tvtime.TVTimeImporter._find_episode")
    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_specials_season_zero(
        self,
        mock_get_metadata,
        mock_map_series,
        mock_find_episode,
    ):
        """Specials (season 0) import directly when TMDB numbering matches."""
        mock_map_series.side_effect = lambda series_id, _: (
            "500" if series_id == "111" else None
        )
        # Should never be needed: the special matches TMDB season 0 directly.
        mock_find_episode.return_value = None

        def meta(media_type, _tmdb, _title, season=None, *, warn=True):  # noqa: ARG001
            if media_type == MediaTypes.TV.value:
                return {"title": "Show", "image": "i", "last_episode_season": 1}
            if media_type == MediaTypes.SEASON.value and season == 0:
                return {
                    "title": "Specials",
                    "image": "i",
                    "max_progress": 3,
                    "episodes": [{"episode_number": 2, "still_path": None}],
                }
            return None

        mock_get_metadata.side_effect = meta

        show_data = (
            "tv_show_name,user_id,tv_show_id,is_followed,is_favorited,nb_episodes_seen\n"
            "Show,1,111,1,0,1\n"
        )
        tracking = (
            "gsi,s_id,ep_id,season_number,key,user_id,created_at,episode_id,"
            "series_name,episode_number\n"
            "watch-episode-1,111,7001,0,k,1,2021-01-01 10:00:00,7001,Show,2\n"
        )
        zip_file = build_zip(
            {
                "user_tv_show_data.csv": show_data,
                "tracking-prod-records-v2.csv": tracking,
            },
        )

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 1)
        episode = Episode.objects.get()
        self.assertEqual(episode.item.season_number, 0)
        self.assertEqual(episode.item.episode_number, 2)
        mock_find_episode.assert_not_called()

    @patch("integrations.imports.tvtime.TVTimeImporter._find_episode")
    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_episode_numbering_fallback(
        self,
        mock_get_metadata,
        mock_map_series,
        mock_find_episode,
    ):
        """A TheTVDB-numbered episode missing on TMDB is resolved by episode id."""
        mock_map_series.side_effect = lambda series_id, _: (
            "500" if series_id == "111" else None
        )
        # TV Time S3E31 resolves to TMDB S1E5 via its TheTVDB episode id.
        mock_find_episode.return_value = {
            "tmdb_show_id": "500",
            "season": 1,
            "episode": 5,
        }

        def meta(media_type, _tmdb, _title, season=None, *, warn=True):  # noqa: ARG001
            if media_type == MediaTypes.TV.value:
                return {
                    "title": "Show",
                    "image": "i",
                    "last_episode_season": 1,
                    "max_progress": 12,
                }
            if media_type == MediaTypes.SEASON.value and season == 1:
                return {
                    "title": "S1",
                    "image": "i",
                    "max_progress": 12,
                    "episodes": [{"episode_number": 5, "still_path": None}],
                }
            # TV Time season 3 does not exist on TMDB.
            return None

        mock_get_metadata.side_effect = meta

        show_data = (
            "tv_show_name,user_id,tv_show_id,is_followed,is_favorited,nb_episodes_seen\n"
            "Show,1,111,1,0,1\n"
        )
        tracking = (
            "gsi,s_id,ep_id,season_number,key,user_id,created_at,episode_id,"
            "series_name,episode_number\n"
            "watch-episode-1,111,9001,3,k,1,2021-01-01 10:00:00,9001,Show,31\n"
        )
        zip_file = build_zip(
            {
                "user_tv_show_data.csv": show_data,
                "tracking-prod-records-v2.csv": tracking,
            },
        )

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 1)
        episode = Episode.objects.get()
        self.assertEqual(episode.item.season_number, 1)
        self.assertEqual(episode.item.episode_number, 5)

    @patch("integrations.imports.tvtime.TVTimeImporter._find_episode")
    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_episode_unresolvable_warns(
        self,
        mock_get_metadata,
        mock_map_series,
        mock_find_episode,
    ):
        """An episode that can't be resolved by id is reported, not crashed."""
        mock_map_series.side_effect = lambda series_id, _: (
            "500" if series_id == "111" else None
        )
        mock_find_episode.return_value = None

        def meta(media_type, _tmdb, _title, season=None, *, warn=True):  # noqa: ARG001
            if media_type == MediaTypes.TV.value:
                return {"title": "Show", "image": "i", "last_episode_season": 1}
            return None

        mock_get_metadata.side_effect = meta

        show_data = (
            "tv_show_name,user_id,tv_show_id,is_followed,is_favorited,nb_episodes_seen\n"
            "Show,1,111,1,0,1\n"
        )
        tracking = (
            "gsi,s_id,ep_id,season_number,key,user_id,created_at,episode_id,"
            "series_name,episode_number\n"
            "watch-episode-1,111,9001,5,k,1,2021-01-01 10:00:00,9001,Show,31\n"
        )
        zip_file = build_zip(
            {
                "user_tv_show_data.csv": show_data,
                "tracking-prod-records-v2.csv": tracking,
            },
        )

        imported_counts, warnings = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts.get(MediaTypes.EPISODE.value, 0), 0)
        self.assertIn("Show S5E31", warnings)

    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_fallback_watched_file(self, mock_get_metadata, mock_map_series):
        """Test using watched_on_episode when the v2 tracking file is absent."""
        mock_get_metadata.side_effect = tv_metadata_side_effect
        mock_map_series.side_effect = lambda series_id, _: (
            "500" if series_id == "111" else None
        )

        watched_simple = (
            "user_id,episode_id,watched_on_source_id,created_at,updated_at,"
            "tv_show_name,episode_season_number,episode_number\n"
            "1,1001,1,2021-01-01 10:00:00,2021-01-01 10:00:00,Test Show,1,1\n"
        )
        zip_file = build_zip(
            {
                "user_tv_show_data.csv": SHOW_DATA,
                "watched_on_episode.csv": watched_simple,
            },
        )

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 1)

    @patch("integrations.imports.tvtime.services.search")
    def test_movie_import(self, mock_search):
        """Test importing watched and watchlisted movies matched by title."""
        catalog = {
            "The Batman": {"media_id": 414906, "title": "The Batman", "image": "b"},
            "Dune: Part Two": {
                "media_id": 693134,
                "title": "Dune: Part Two",
                "image": "d",
            },
        }

        def search_side_effect(_, query, __):
            match = catalog.get(query)
            results = (
                [
                    {
                        "source": Sources.TMDB.value,
                        "media_type": MediaTypes.MOVIE.value,
                        **match,
                    },
                ]
                if match
                else []
            )
            return {"results": results}

        mock_search.side_effect = search_side_effect

        v1_movies = (
            "type,entity_type,movie_name,release_date,watch_date,created_at\n"
            "watch,movie,The Batman,2022-03-04 00:00:00,2022-04-01 00:00:00,"
            "2022-04-01 00:00:00\n"
            # rewatch duplicate of the same movie -> deduped
            "watch,movie,The Batman,2022-03-04 00:00:00,2022-05-01 00:00:00,"
            "2022-05-01 00:00:00\n"
            "towatch,movie,Dune: Part Two,2024-03-01 00:00:00,,2024-01-01 00:00:00\n"
        )
        zip_file = build_zip({"tracking-prod-records.csv": v1_movies})

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts[MediaTypes.MOVIE.value], 2)

        watched = Movie.objects.get(item__media_id="414906")
        self.assertEqual(watched.status, Status.COMPLETED.value)
        self.assertEqual(watched.progress, 1)

        planned = Movie.objects.get(item__media_id="693134")
        self.assertEqual(planned.status, Status.PLANNING.value)

    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_list_import(self, mock_get_metadata, mock_map_series):
        """Test importing a TV Time custom list of series (movies skipped)."""
        mock_get_metadata.return_value = {"title": "A Show", "image": "s.jpg"}
        mock_map_series.side_effect = lambda series_id, _: {
            "111": "500",
            "222": "600",
        }.get(series_id)

        collection = (
            "lists,user_id,s_key,list_count,type,name,description,created_at,"
            "ordering,is_public,objects\n"
            "[map[created_at:1.6e+09 description:my faves fanart:[u] is_public:true "
            "name:My Faves order:<nil> posters:[p] s_key:my-faves type:list "
            "updated_at:1.6e+09 user_id:4.4e+07]],44818765,collection,,,,,,,,\n"
            ",44818765,my-faves,,list,,,2021-07-25 10:00:43,0,false,"
            "[map[created_at:1.6e+09 id:111 type:series] "
            "map[created_at:1.6e+09 id:222 type:series] "
            "map[created_at:1.6e+09 type:movie uuid:abc-123]]\n"
        )
        zip_file = build_zip({"lists-prod-lists.csv": collection})

        _, warnings = tvtime.importer(zip_file, self.user, "new")

        custom_list = CustomList.objects.get(owner=self.user, name="My Faves")
        self.assertEqual(custom_list.description, "my faves")
        self.assertEqual(
            CustomListItem.objects.filter(custom_list=custom_list).count(),
            2,
        )
        self.assertIn("skipped 1 list movie", warnings)

    def test_parse_list_items(self):
        """Test parsing the Go-map dump of list items."""
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")
        blob = (
            "[map[created_at:1.6e+09 id:83322 type:series] "
            "map[created_at:1.6e+09 type:movie uuid:1f85-abc]]"
        )
        self.assertEqual(
            importer_instance._parse_list_items(blob),
            [("series", "83322"), ("movie", "1f85-abc")],
        )

    @patch("integrations.imports.tvtime.services.search")
    def test_list_movie_resolved_by_uuid(self, mock_search):
        """A movie in a list resolves via the uuid of a matched watch-history movie."""
        mock_search.return_value = {
            "results": [
                {
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": 809,
                    "title": "Zootopia",
                    "image": "z",
                },
            ],
        }

        # Zootopia appears both as a watched movie (with uuid) and in a list.
        movie_uuid = "33a5696a-ccd0-4e8d-b8c7-5733f6a182b4"
        v1_movies = (
            "uuid,type,entity_type,movie_name,release_date,watch_date,created_at\n"
            f"{movie_uuid},watch,movie,Zootopia,2016-02-11 00:00:00,"
            "2016-03-01 00:00:00,2016-03-01 00:00:00\n"
        )
        lists = (
            "lists,user_id,s_key,list_count,type,name,description,created_at,"
            "ordering,is_public,objects\n"
            ",44818765,my-films,,list,My Films,,2021-07-25 10:00:43,0,false,"
            f"[map[created_at:1.6e+09 type:movie uuid:{movie_uuid}]]\n"
        )
        zip_file = build_zip(
            {
                "tracking-prod-records.csv": v1_movies,
                "lists-prod-lists.csv": lists,
            },
        )

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts.get(MediaTypes.MOVIE.value), 1)
        custom_list = CustomList.objects.get(owner=self.user, name="My Films")
        item = CustomListItem.objects.get(custom_list=custom_list).item
        self.assertEqual(item.media_id, "809")
        self.assertEqual(item.media_type, MediaTypes.MOVIE.value)

    @patch("integrations.imports.tvtime.services.search")
    def test_movie_non_english_title_normalized(self, mock_search):
        """A stylized Japanese movie title matches after normalization."""
        stylized = "ワンピース \uff5eハートオブ ゴールド\uff5e"
        normalized = "ワンピースハートオブゴールド"

        def search_side_effect(_, query, __):
            if query == normalized:
                return {
                    "results": [
                        {
                            "source": Sources.TMDB.value,
                            "media_type": MediaTypes.MOVIE.value,
                            "media_id": 424840,
                            "title": "One Piece: Heart of Gold",
                            "image": "x",
                        },
                    ],
                }
            return {"results": []}

        mock_search.side_effect = search_side_effect

        v1_movies = (
            "type,entity_type,movie_name,release_date,watch_date,created_at\n"
            f"watch,movie,{stylized},2016-07-16 00:00:00,2016-08-01 00:00:00,"
            "2016-08-01 00:00:00\n"
        )
        zip_file = build_zip({"tracking-prod-records.csv": v1_movies})

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts.get(MediaTypes.MOVIE.value), 1)
        self.assertTrue(Movie.objects.filter(item__media_id="424840").exists())
        # original + collapsed + spaceless variants were tried
        self.assertEqual(mock_search.call_count, 3)

    def test_movie_search_queries(self):
        """Test the normalized query variants generated for a movie title."""
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")
        stylized = "ワンピース \uff5eハートオブ ゴールド\uff5e"
        self.assertEqual(
            importer_instance._movie_search_queries(stylized),
            [
                stylized,
                "ワンピース ハートオブ ゴールド",
                "ワンピースハートオブゴールド",
            ],
        )

    def test_invalid_zip(self):
        """Test that a non-zip upload raises a clear error."""
        with self.assertRaises(MediaImportError):
            tvtime.importer(io.BytesIO(b"not a zip"), self.user, "new")

    def test_missing_known_files(self):
        """Test that a zip without recognized files raises an error."""
        zip_file = build_zip({"random.csv": "a,b\n1,2\n"})
        with self.assertRaises(MediaImportError):
            tvtime.importer(zip_file, self.user, "new")

    def test_normalize_name(self):
        """Test the filename normalization used to detect export files."""
        self.assertEqual(
            tvtime._normalize_name("abc123-tracking-prod-records-v2.csv"),
            "abc123trackingprodrecordsv2csv",
        )
        self.assertEqual(
            tvtime._normalize_name("dir/ratings-3-prod-episode_votes.csv"),
            "ratings3prodepisodevotescsv",
        )

    @patch("integrations.imports.tvtime.tmdb.find")
    def test_map_series(self, mock_find):
        """Test mapping a TVDB series id to a TMDB id."""
        mock_find.return_value = {"tv_results": [{"id": 1396}]}
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")

        self.assertEqual(importer_instance._map_series("81189", "Breaking Bad"), "1396")
        # cached on the second call
        self.assertEqual(importer_instance._map_series("81189", "Breaking Bad"), "1396")
        mock_find.assert_called_once()

    @patch("integrations.imports.tvtime.services.search")
    @patch("integrations.imports.tvtime.tmdb.find")
    def test_map_series_title_fallback(self, mock_find, mock_search):
        """A show with no TheTVDB link on TMDB is matched by title search."""
        mock_find.return_value = {"tv_results": []}
        mock_search.return_value = {
            "results": [{"media_id": 24313, "title": "Gumball", "image": "g"}],
        }
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")

        self.assertEqual(importer_instance._map_series("999", "Gumball"), "24313")
        self.assertEqual(importer_instance.warnings, [])

    @patch("integrations.imports.tvtime.services.search")
    @patch("integrations.imports.tvtime.tmdb.find")
    def test_map_series_not_found(self, mock_find, mock_search):
        """Test a warning is added when a series can't be matched at all."""
        mock_find.return_value = {"tv_results": []}
        mock_search.return_value = {"results": []}
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")

        self.assertIsNone(importer_instance._map_series("999", "Unknown Show"))
        self.assertTrue(
            any("Unknown Show" in warning for warning in importer_instance.warnings),
        )

    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_new_mode_adds_missing_episodes_to_existing_show(
        self,
        mock_get_metadata,
        mock_map_series,
    ):
        """A show the user already tracks only gets the episodes it is missing."""
        mock_get_metadata.side_effect = tv_metadata_side_effect
        mock_map_series.side_effect = lambda series_id, _: (
            "500" if series_id == "111" else None
        )
        tv_item = Item.objects.create(
            media_id="500",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Test Show",
            image="tv.jpg",
        )
        season_item = Item.objects.create(
            media_id="500",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            season_number=1,
            title="Test Show",
            image="season.jpg",
        )
        episode_item = Item.objects.create(
            media_id="500",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            season_number=1,
            episode_number=1,
            title="Test Show",
            image="1.jpg",
        )
        # bulk_create skips the model saves, which create seasons from TMDB
        tv = TV(item=tv_item, user=self.user, status=Status.IN_PROGRESS.value)
        TV.objects.bulk_create([tv])
        season = Season(
            item=season_item,
            user=self.user,
            related_tv=tv,
            status=Status.IN_PROGRESS.value,
        )
        Season.objects.bulk_create([season])
        Episode.objects.bulk_create(
            [
                Episode(
                    item=episode_item,
                    related_season=season,
                    end_date=timezone.now(),
                ),
            ],
        )

        zip_file = build_zip(
            {
                "user_tv_show_data.csv": SHOW_DATA,
                "tracking-prod-records-v2.csv": TRACKING_V2,
            },
        )
        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        # Only the missing episode 2 is added, to the existing show and season
        self.assertNotIn(MediaTypes.TV.value, imported_counts)
        self.assertNotIn(MediaTypes.SEASON.value, imported_counts)
        self.assertEqual(imported_counts[MediaTypes.EPISODE.value], 1)
        self.assertEqual(TV.objects.filter(user=self.user).count(), 1)
        self.assertEqual(
            sorted(
                Episode.objects.filter(related_season=season).values_list(
                    "item__episode_number",
                    flat=True,
                ),
            ),
            [1, 2],
        )
        # Episode 2 is the finale, so the existing season and show are completed
        season.refresh_from_db()
        self.assertEqual(season.status, Status.COMPLETED.value)
        tv.refresh_from_db()
        self.assertEqual(tv.status, Status.COMPLETED.value)

    @patch("integrations.imports.tvtime.services.search")
    def test_new_mode_completes_existing_planned_movie(self, mock_search):
        """A watched movie the user planned is completed instead of duplicated."""
        mock_search.return_value = {
            "results": [
                {
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": 414906,
                    "title": "The Batman",
                    "image": "b",
                },
            ],
        }
        item = Item.objects.create(
            media_id="414906",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="The Batman",
            image="b",
        )
        movie = Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.PLANNING.value,
        )

        v1_movies = (
            "type,entity_type,movie_name,release_date,watch_date,created_at\n"
            "watch,movie,The Batman,2022-03-04 00:00:00,2022-04-01 00:00:00,"
            "2022-04-01 00:00:00\n"
        )
        zip_file = build_zip({"tracking-prod-records.csv": v1_movies})
        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertNotIn(MediaTypes.MOVIE.value, imported_counts)
        self.assertEqual(Movie.objects.filter(user=self.user).count(), 1)
        movie.refresh_from_db()
        self.assertEqual(movie.status, Status.COMPLETED.value)
        self.assertEqual(movie.progress, 1)
        self.assertEqual(movie.end_date.date().isoformat(), "2022-04-01")

    def test_password_protected_zip(self):
        """A password-protected export asks for a zip without a password."""
        zip_bytes = bytearray(
            build_zip({"tracking-prod-records-v2.csv": TRACKING_V2}).getvalue(),
        )
        # zipfile can't write encrypted members, so set the encrypted flag (bit 0)
        # in the central directory, which is where the reader gets it from
        header = zip_bytes.index(b"PK\x01\x02")
        zip_bytes[header + 8] |= 0x1
        buffer = io.BytesIO(bytes(zip_bytes))

        with self.assertRaises(MediaImportError) as ctx:
            tvtime.importer(buffer, self.user, "new")
        self.assertIn("password-protected", str(ctx.exception))

    @patch("integrations.imports.tvtime.MAX_EXPORT_UNCOMPRESSED_BYTES", 10)
    def test_export_too_large(self):
        """An export whose CSV files are too large isn't read."""
        zip_file = build_zip({"tracking-prod-records-v2.csv": TRACKING_V2})

        with self.assertRaises(MediaImportError) as ctx:
            tvtime.importer(zip_file, self.user, "new")
        self.assertIn("too large", str(ctx.exception))

    def test_parse_list_metadata(self):
        """Each list keeps its own fields when another one misses some."""
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")
        blob = (
            "[map[created_at:1.6e+09 fanart:[u] is_public:true name:No Description "
            "order:<nil> posters:[p q] s_key:first type:list] "
            "map[created_at:1.6e+09 description:second one fanart:[] "
            "name:Top list: 2020 order:2 posters:[] s_key:second type:list]]"
        )

        self.assertEqual(
            importer_instance._parse_list_metadata(blob),
            {
                "first": {"name": "No Description", "description": ""},
                "second": {"name": "Top list: 2020", "description": "second one"},
            },
        )

    def test_parse_list_metadata_keeps_colons_in_values(self):
        """A word followed by a colon in a value isn't read as a key."""
        importer_instance = TVTimeImporter(io.BytesIO(), self.user, "new")
        blob = (
            "[map[created_at:1.6e+09 description:Shows to watch: comedies "
            "fanart:[u] is_public:true name:Weekend plan: relax order:<nil> "
            "posters:[p] s_key:weekend type:list updated_at:1.6e+09]]"
        )

        self.assertEqual(
            importer_instance._parse_list_metadata(blob),
            {
                "weekend": {
                    "name": "Weekend plan: relax",
                    "description": "Shows to watch: comedies",
                },
            },
        )


def provider_error(status_code):
    """Return a TMDB ProviderAPIError with the given HTTP status code."""
    response = requests.Response()
    response.status_code = status_code
    return services.ProviderAPIError(
        Sources.TMDB.value,
        requests.exceptions.HTTPError(response=response),
    )


class TVTimeImporterEdgeCases(TestCase):
    """Test the TV Time importer's error and fallback paths."""

    def setUp(self):
        """Create user and importer for the tests."""
        credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**credentials)
        self.importer = TVTimeImporter(io.BytesIO(), self.user, "new")

    def test_unsupported_compression(self):
        """An archive member that can't be decompressed asks for a new zip."""
        zip_file = build_zip({"user_tv_show_data.csv": SHOW_DATA})

        with (
            patch.object(zipfile.ZipFile, "read", side_effect=NotImplementedError),
            self.assertRaisesMessage(MediaImportError, "unsupported compression"),
        ):
            tvtime.importer(zip_file, self.user, "new")

    def test_csv_not_utf8(self):
        """A CSV that isn't UTF-8 names the file that couldn't be read."""
        zip_file = build_zip({"user_tv_show_data.csv": b"tv_show_name\n\xff\xfe\n"})

        with self.assertRaisesMessage(MediaImportError, "user_tv_show_data.csv"):
            tvtime.importer(zip_file, self.user, "new")

    @patch("integrations.imports.tvtime.TVTimeImporter._map_series")
    @patch("integrations.imports.tvtime.TVTimeImporter._get_metadata")
    def test_followed_shows_file(self, mock_get_metadata, mock_map_series):
        """Shows only in followed_tv_show.csv are imported as planned."""
        mock_get_metadata.side_effect = tv_metadata_side_effect
        mock_map_series.side_effect = lambda series_id, _: (
            "700" if series_id == "333" else None
        )
        followed = (
            "tv_show_id,tv_show_name,active\n333,Followed Show,1\n,No Id Show,1\n"
        )
        zip_file = build_zip({"followed_tv_show.csv": followed})

        imported_counts, _ = tvtime.importer(zip_file, self.user, "new")

        self.assertEqual(imported_counts[MediaTypes.TV.value], 1)
        planned = TV.objects.get(item__media_id="700")
        self.assertEqual(planned.status, Status.PLANNING.value)

    def test_watched_entry_without_series_id(self):
        """A watched episode without a series id is skipped with a warning."""
        self.importer._add_watched_entry(
            {},
            series_id="",
            series_name="Mystery Show",
            season="1",
            episode="1",
            episode_id="e1",
            watched_at=None,
        )

        self.assertEqual(
            self.importer.warnings,
            ["Mystery Show: could not determine its TV Time series id."],
        )

    def test_watched_entry_with_bad_numbers(self):
        """A watched episode with a non-numeric season is skipped silently."""
        watched = {}
        self.importer._add_watched_entry(
            watched,
            series_id="111",
            series_name="Test Show",
            season="special",
            episode="1",
            episode_id="e1",
            watched_at=None,
        )

        self.assertEqual(watched, {})
        self.assertEqual(self.importer.warnings, [])

    def test_comments_warning(self):
        """A comments file in the export adds a warning that they're skipped."""
        zip_file = build_zip(
            {
                "user_tv_show_data.csv": SHOW_DATA.splitlines()[0] + "\n",
                "comments.csv": "id,comment\n1,Nice\n",
            },
        )

        _, warnings = tvtime.importer(zip_file, self.user, "new")

        self.assertIn("Comments were not imported", warnings)

    @patch("integrations.imports.tvtime.services.get_media_metadata")
    def test_get_metadata_not_found(self, mock_metadata):
        """A season missing from TMDB is skipped with a warning naming it."""
        mock_metadata.side_effect = provider_error(404)

        result = self.importer._get_metadata(
            MediaTypes.SEASON.value,
            "500",
            "Test Show",
            2,
        )

        self.assertIsNone(result)
        self.assertEqual(
            self.importer.warnings,
            [f"Test Show S2: not found in {Sources.TMDB.label} with ID 500."],
        )

    @patch("integrations.imports.tvtime.services.get_media_metadata")
    def test_get_metadata_not_found_without_warning(self, mock_metadata):
        """A lookup that isn't meant to warn stays quiet on a 404."""
        mock_metadata.side_effect = provider_error(404)

        result = self.importer._get_metadata(
            MediaTypes.TV.value,
            "500",
            "Test Show",
            warn=False,
        )

        self.assertIsNone(result)
        self.assertEqual(self.importer.warnings, [])

    @patch("integrations.imports.tvtime.services.get_media_metadata")
    def test_get_metadata_other_errors_raise(self, mock_metadata):
        """Errors other than a 404 aren't hidden."""
        mock_metadata.side_effect = provider_error(500)

        with self.assertRaises(services.ProviderAPIError):
            self.importer._get_metadata(MediaTypes.TV.value, "500", "Test Show")

    @patch("integrations.imports.tvtime.tmdb.find")
    def test_find_episode(self, mock_find):
        """A TheTVDB episode id resolves to its TMDB show, season and episode."""
        mock_find.return_value = {
            "tv_episode_results": [
                {"show_id": 500, "season_number": 2, "episode_number": 3},
            ],
        }

        self.assertEqual(
            self.importer._find_episode("9001"),
            {"tmdb_show_id": "500", "season": 2, "episode": 3},
        )

    @patch("integrations.imports.tvtime.tmdb.find")
    def test_find_episode_unresolved(self, mock_find):
        """An episode id TMDB doesn't know, or can't look up, gives None."""
        self.assertIsNone(self.importer._find_episode(""))

        mock_find.return_value = {"tv_episode_results": []}
        self.assertIsNone(self.importer._find_episode("9001"))

        mock_find.side_effect = provider_error(500)
        self.assertIsNone(self.importer._find_episode("9002"))

    @patch("integrations.imports.tvtime.services.search")
    @patch("integrations.imports.tvtime.tmdb.find")
    def test_map_series_find_error_falls_back_to_search(self, mock_find, mock_search):
        """A failed TheTVDB lookup falls back to the title search."""
        mock_find.side_effect = provider_error(500)
        mock_search.return_value = {
            "results": [{"media_id": 24313, "title": "Gumball", "image": "g"}],
        }

        self.assertEqual(self.importer._map_series("999", "Gumball"), "24313")

    @patch("integrations.imports.tvtime.services.search")
    def test_search_tv_failures(self, mock_search):
        """The title search gives None without a name or when TMDB fails."""
        self.assertIsNone(self.importer._search_tv(""))

        mock_search.side_effect = provider_error(500)
        self.assertIsNone(self.importer._search_tv("Gumball"))

    @patch("integrations.imports.tvtime.TVTimeImporter._process_series")
    def test_unexpected_series_error(self, mock_process_series):
        """An unexpected error names the series it happened on."""
        mock_process_series.side_effect = KeyError("episodes")
        self.importer.show_meta["111"] = {"name": "Test Show"}

        with self.assertRaisesMessage(
            MediaImportUnexpectedError,
            "Error processing TV Time series: Test Show",
        ):
            self.importer._process_watched({"111": []})

    def test_parse_dt(self):
        """Timestamps without a timezone are read in the server's timezone."""
        self.assertIsNone(self.importer._parse_dt(""))

        parsed = self.importer._parse_dt("2021-01-01 10:00:00")
        self.assertTrue(timezone.is_aware(parsed))


class TVTimeImportView(TestCase):
    """Test the TV Time import view and task."""

    def setUp(self):
        """Create and log in a user."""
        credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**credentials)
        self.client.login(**credentials)

    @patch("integrations.views.tasks.import_tvtime.delay")
    def test_missing_file(self, mock_delay):
        """Posting without a zip shows an error and queues nothing."""
        response = self.client.post(reverse("import_tvtime"), {"mode": "new"})

        self.assertRedirects(response, reverse("import_data"))
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertEqual(messages, ["TV Time export zip file is required."])
        mock_delay.assert_not_called()

    @patch("integrations.views.tasks.import_tvtime.delay")
    def test_queues_import(self, mock_delay):
        """Posting a zip queues the import task with the chosen mode."""
        upload = SimpleUploadedFile(
            "tvtime.zip",
            build_zip({"user_tv_show_data.csv": SHOW_DATA}).getvalue(),
            content_type="application/zip",
        )

        response = self.client.post(
            reverse("import_tvtime"),
            {"mode": "overwrite", "tvtime_zip": upload},
        )

        self.assertRedirects(response, reverse("import_data"))
        mock_delay.assert_called_once()
        self.assertEqual(mock_delay.call_args.kwargs["user_id"], self.user.id)
        self.assertEqual(mock_delay.call_args.kwargs["mode"], "overwrite")

    @patch("integrations.tasks.import_media")
    def test_task_runs_tvtime_importer(self, mock_import_media):
        """The task runs the shared import with the TV Time importer."""
        mock_import_media.return_value = "Imported 1 TV show."

        result = tasks.import_tvtime(file="zip", user_id=self.user.id, mode="new")

        self.assertEqual(result, "Imported 1 TV show.")
        mock_import_media.assert_called_once_with(
            tvtime.importer,
            "zip",
            self.user.id,
            "new",
        )
