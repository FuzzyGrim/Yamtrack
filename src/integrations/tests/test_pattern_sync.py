"""P2: no sync, import or webhook beats what you did by hand.

The rules: running a sync twice equals running it once, and after a manual edit
or delete running it again changes nothing. A live webhook is the one exception
for deletes: it reports a play happening now, so it may bring the title back.
Overwrite mode is left out, as replacing your entries is what you ask it for.
"""

import ast
import json
import zipfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from app import tracking
from app.models import TV, Anime, Episode, Season
from app.tests.pattern_fixtures import (
    TYPES,
    Forms,
    entry,
    item,
    model,
    providers,
    rolled_back,
)
from events.calendar.tv import reopen_completed_tv_with_new_seasons
from events.models import Event
from integrations import exports, importrun
from integrations.imports import (
    anilist,
    helpers,
    jellyfin,
    kitsu,
    mal,
    simkl,
    steam,
    trakt,
    yamtrack,
)
from integrations.models import Removed
from integrations.webhooks.emby import EmbyWebhookProcessor
from integrations.webhooks.jellyfin import JellyfinWebhookProcessor
from integrations.webhooks.kodi import KodiWebhookProcessor
from integrations.webhooks.plex import PlexWebhookProcessor
from listens import editing, games_live
from listens.ingest import record
from listens.models import Listen, NowPlaying
from ownership.jellyfin import list_available

MOCK = Path(__file__).resolve().parent / "mock_data"


def library(user):
    """Return every tracked row of the user, as the importers' own snapshot."""
    return {k: row["fields"] for k, (row, _title) in importrun.snapshot(user).items()}


class SyncCase(TestCase):
    """A logged in user, fake providers, and the helpers every sync test needs."""

    def setUp(self):
        """One user."""
        self.user = get_user_model().objects.create_user(username="u")
        self.client.force_login(self.user)
        providers(self)

    def delete_by_hand(self, media):
        """Press Delete on the edit screen."""
        kind = media.item.media_type
        self.client.post(
            reverse("media_delete"), {"instance_id": media.pk, "media_type": kind}
        )
        self.assertFalse(model(kind).objects.filter(pk=media.pk).exists())

    def edit_by_hand(self, media, **changes):
        """Open the edit screen, change some fields and press Update."""
        it = media.item
        args = [it.source, it.media_type, it.media_id]
        page = self.client.get(
            reverse("track_modal", args=args), {"instance_id": media.pk}
        )
        form = next(
            f
            for f in Forms(page.content.decode()).forms
            if "media_save" in f["attrs"].get("hx-post", "")
        )
        self.client.post(reverse("media_save"), {**form["data"], **changes})

    def assert_sync_respects_you(self, sync):
        """Run a sync, then check the three rules against everything it made."""
        sync()
        once = library(self.user)
        self.assertTrue(once, "the sync imported nothing, so nothing is proven")
        sync()
        self.assertEqual(library(self.user), once, "twice is not once")

        for kind, pk in list(once):
            if kind in ("season", "episode"):
                continue
            with rolled_back(self, deleted=(kind, pk)):
                self.delete_by_hand(model(kind).objects.get(pk=pk))
                left = library(self.user)
                sync()
                self.assertEqual(library(self.user), left)

        for kind, pk in list(once):
            if kind in ("season", "episode", "tv"):
                continue
            media = model(kind).objects.get(pk=pk)
            lowered = {"progress": "0"} if kind != "movie" else {}
            for changes in (
                {"status": "Paused"},
                {"status": "In progress", **lowered},
                {"score": "", "notes": ""},
                {"start_date": "", "end_date": ""},
            ):
                with rolled_back(self, edited=(kind, pk), changes=changes):
                    self.edit_by_hand(media, **changes)
                    left = library(self.user)
                    sync()
                    self.assertEqual(library(self.user), left)


class ImporterTests(SyncCase):
    """Every importer that can run on a schedule."""

    def test_yamtrack_every_media_type(self):
        """Export a library holding every type, then import it back."""
        done = {"status": "Completed", "score": 8, "notes": "n"}
        when = timezone.now().replace(second=0, microsecond=0) - timedelta(days=30)
        for kind in TYPES:
            if kind != "tv":
                entry(
                    self.user,
                    kind,
                    progress=3,
                    start_date=when,
                    end_date=when,
                    **done,
                )
        season = entry(self.user, "season", "show", **done)
        Episode.objects.bulk_create(
            [
                Episode(
                    related_season=season,
                    item=item("episode", "show", season=1, episode=n),
                    end_date=when,
                )
                for n in (1, 2)
            ]
        )
        data = "".join(exports.generate_rows(self.user)).encode()

        def sync():
            yamtrack.importer(BytesIO(data), self.user, "new")

        self.assert_sync_respects_you(sync)

        with rolled_back(self, deleted="one episode"):
            Season.objects.get(pk=season.pk).unwatch(2)
            sync()
            self.assertFalse(Episode.objects.filter(item__episode_number=2))
        with rolled_back(self, deleted="whole season"):
            media = Season.objects.get(pk=season.pk)
            self.delete_by_hand(media)
            sync()
            self.assertFalse(Season.objects.filter(item=season.item))

    def test_list_services(self):
        """MyAnimeList, AniList and Kitsu read a whole list every time."""

        def response(name):
            return json.loads((MOCK / name).read_text())

        def by_address(_provider, _method, url, **_kwargs):
            if "kitsu" in url:
                if "users" in url:
                    return {"data": [{"id": "1"}]}
                kind = "manga" if "manga" in str(_kwargs) else "anime"
                return response(f"import_kitsu_{kind}.json")
            if "myanimelist" in url:
                kind = "manga" if "mangalist" in url else "anime"
                return response(f"import_mal_{kind}.json")
            return response("import_anilist.json")

        for name, sync in (
            ("mal", lambda: mal.importer("name", self.user, "new")),
            ("anilist", lambda: anilist.importer(None, self.user, "new", "name")),
            ("kitsu", lambda: kitsu.importer("1", self.user, "new")),
        ):
            with (
                rolled_back(self, service=name),
                patch("app.providers.services.api_request", side_effect=by_address),
            ):
                self.assert_sync_respects_you(sync)

    def test_simkl(self):
        """SIMKL: a show, a film and an anime."""
        when = "2023-01-02T00:00:00Z"

        def row(key, title, ids, status, **extra):
            return {
                key: {"title": title, "ids": ids},
                "status": status,
                "user_rating": 8,
                "added_to_watchlist_at": when,
                "last_watched_at": when,
                "memo": {},
                **extra,
            }

        watched = [{"number": 1, "episodes": [{"number": 1, "watched_at": when}]}]
        lists = {
            "shows": [row("show", "S", {"tmdb": 1}, "watching", seasons=watched)],
            "movies": [row("movie", "M", {"tmdb": 2}, "completed")],
            "anime": [
                row("show", "A", {"mal": 3}, "watching", watched_episodes_count=5)
            ],
        }
        token = helpers.encrypt("t")
        with patch.object(simkl.SimklImporter, "_get_user_list", return_value=lists):
            self.assert_sync_respects_you(
                lambda: simkl.importer(token, self.user, "new")
            )

    def test_trakt_history(self):
        """Trakt, through the same processing its scheduled sync uses."""
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as zipped:
            for path in sorted((MOCK / "trakt_export").glob("*.json")):
                zipped.writestr(path.name, path.read_text())

        def sync():
            archive.seek(0)
            trakt.TraktExportImporter(archive, self.user, "new").import_data()

        self.assert_sync_respects_you(sync)

    @override_settings(ML_STEAM_OWNERSHIP=False, STEAM_API_KEY="k")
    def test_steam(self):
        """Steam: one game played lately, one not."""
        games = [
            {"appid": 1, "name": "A", "playtime_forever": 100, "playtime_2weeks": 9},
            {"appid": 2, "name": "B", "playtime_forever": 100, "playtime_2weeks": 0},
        ]
        with (
            patch(
                "app.providers.services.api_request",
                return_value={"response": {"games": games}},
            ),
            patch.object(steam, "external_game", side_effect=lambda appid, _: appid),
        ):
            self.assert_sync_respects_you(
                lambda: steam.importer("id", self.user, "new")
            )

    def test_every_importer_goes_through_the_shared_writer(self):
        """The delete rule lives in bulk_create_media, so none may write around it."""
        for path in Path(helpers.__file__).parent.glob("*.py"):
            if path.stem in ("__init__", "helpers"):
                continue
            tree = ast.parse(path.read_text())
            names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
            with self.subTest(importer=path.stem):
                self.assertFalse(names & {"bulk_create", "bulk_create_with_history"})
                # these two hand over to another reader
                if path.stem not in ("jellyfin", "storygraph"):
                    self.assertIn("bulk_create_media", names)


@override_settings(
    JELLYFIN_URL="http://jf.invalid",
    JELLYFIN_NOW_KEY="k",
    ML_JELLYFIN_USERS="server:u",
)
class JellyfinHistoryTests(SyncCase):
    """The ten minute job that reads what Jellyfin says you played."""

    def setUp(self):
        """One film, one episode and one anime episode, all played yesterday."""
        super().setUp()
        self.user.anime_enabled = True
        self.user.save(update_fields=["anime_enabled"])
        yesterday = (timezone.now() - timedelta(days=1)).isoformat()

        def played(kind, **more):
            seen = {"LastPlayedDate": yesterday, "Played": True}
            return {"Type": kind, "Name": "N", "UserData": seen, **more}

        def episode(series, number):
            where = {"SeriesId": series, "SeriesName": series, "ProviderIds": {}}
            return played("Episode", ParentIndexNumber=1, IndexNumber=number, **where)

        items = [
            played("Movie", ProviderIds={"Tmdb": "2"}),
            episode("show", 1),
            episode("anime", 2),
        ]
        series = [
            {"Id": "show", "ProviderIds": {"Tmdb": "1"}},
            {"Id": "anime", "ProviderIds": {"Tmdb": "7", "Tvdb": "9"}},
        ]

        def answer(path, **params):
            if path == "/Users":
                return [{"Name": "server", "Id": "1"}]
            if params.get("IncludeItemTypes") == "Series":
                return {"Items": series}
            return {"Items": items, "TotalRecordCount": len(items)}

        mappings = "integrations.webhooks.anime_mappings."
        for target, value in (
            ("integrations.imports.jellyfin._get", answer),
            (mappings + "fetch_mapping_data", lambda: {"tvdb_show:9:s1": {}}),
            (
                mappings + "get_mal_id_from_tvdb",
                lambda _m, tvdb, _s, n: (3, n) if str(tvdb) == "9" else (None, None),
            ),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def sync(self):
        """Run the job."""
        jellyfin.importer("", self.user, "new", recent_days=2)

    def test_the_three_rules(self):
        """Twice is once; deletes and edits stay."""
        self.assert_sync_respects_you(self.sync)

    def test_anime_stays_anime(self):
        """An anime episode without ids of its own is not filed as a TV show."""
        self.sync()
        self.assertEqual(Anime.objects.get().item.media_id, "3")
        self.assertFalse(TV.objects.filter(item__media_id="7"))

    def test_a_removed_episode_stays_removed(self):
        """Unwatching on the season page is not undone by the next run."""
        self.sync()
        Season.objects.get(user=self.user).unwatch(1)
        self.sync()
        self.assertFalse(Episode.objects.filter(related_season__user=self.user))


class WebhookTests(SyncCase):
    """A player that reports the same play twice has played it once."""

    def test_same_play_twice(self):
        """Films, episodes and anime, from every player."""
        jelly = {"Event": "Stop", "Item": {"UserData": {"Played": True}}}
        players = {
            JellyfinWebhookProcessor: jelly,
            KodiWebhookProcessor: jelly,
            PlexWebhookProcessor: {"event": "media.scrobble"},
            EmbyWebhookProcessor: {
                "Event": "playback.stop",
                "PlaybackInfo": {"PlayedToCompletion": True},
            },
        }
        plays = {
            "film": lambda c, p: c._handle_movie("2", p, self.user),
            "episode": lambda c, p: c._handle_tv_episode("1", 1, 1, p, self.user),
            "finale": lambda c, p: c._handle_tv_episode("1", 1, 3, p, self.user),
            "anime": lambda c, p: c._handle_anime("3", 5, p, self.user),
            "anime finale": lambda c, p: c._handle_anime("3", 24, p, self.user),
        }
        for cls, payload in players.items():
            for what, play in plays.items():
                with rolled_back(self, player=cls.__name__, what=what):
                    play(cls(), payload)
                    once = library(self.user)
                    self.assertTrue(once)
                    play(cls(), payload)
                    now = library(self.user)
                    for row in (*once.values(), *now.values()):
                        row.pop("progressed_at", None)
                    self.assertEqual(now, once)


class OtherWritersTests(SyncCase):
    """Jobs that are not imports but still write to your lists."""

    def test_a_new_season_does_not_bring_back_a_removed_one(self):
        """The calendar reopens finished shows, but not for a season you removed."""
        show = entry(self.user, "tv", "1", "tmdb", status="Completed")
        second = item("season", "1", "tmdb", season=2)
        events = [Event(item=second, datetime=timezone.now() + timedelta(days=9))]

        def reload():
            reopen_completed_tv_with_new_seasons(show.item, [second], events)

        with rolled_back(self, why="a season you never had is added once"):
            reload()
            once = library(self.user)
            reload()
            self.assertEqual(library(self.user), once)
            self.assertTrue(Season.objects.filter(item=second))
        with rolled_back(self, why="removed by hand"):
            reload()
            self.delete_by_hand(Season.objects.get(item=second))
            TV.objects.filter(pk=show.pk).update(status="Completed")
            reload()
            self.assertFalse(Season.objects.filter(item=second))
            self.assertEqual(TV.objects.get(pk=show.pk).status, "Completed")

    def test_server_mirrors_do_not_relist_a_removed_title(self):
        """Jellyfin, Plex and Emby list what is on the server as Available."""
        server = [
            {"Id": "a", "Type": "Movie", "ProviderIds": {"Tmdb": "2"}},
            {"Id": "b", "Type": "Series", "ProviderIds": {"Tmdb": "1"}},
        ]
        self.assertEqual(list_available(self.user, server), 2)
        self.assertEqual(list_available(self.user, server), 0)
        for kind, pk in list(library(self.user)):
            self.delete_by_hand(model(kind).objects.get(pk=pk))
        self.assertEqual(list_available(self.user, server), 0)

    def test_a_game_that_stops_twice_is_counted_once(self):
        """A watcher repeating "stopped" adds the minutes once."""
        game = entry(self.user, "game", title="Doom", progress=10)
        NowPlaying.objects.create(
            user=self.user,
            source="game:x",
            track="Doom",
            client=games_live.GAME,
            started_at=timezone.now() - timedelta(minutes=30),
        )
        for _ in range(2):
            self.client.post(
                reverse("ml_games_playing"),
                {"stopped": True, "source": "x"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Token {self.user.token}",
            )
        game.refresh_from_db()
        self.assertEqual(game.progress, 40)

    def test_a_deleted_listen_stays_deleted(self):
        """Another source reporting the same play does not bring it back."""
        when = timezone.now().replace(microsecond=0) - timedelta(hours=1)
        listen, _ = record(self.user, "koito", "1", when, "Artist", "Song")
        editing.delete_listen(self.user, listen.song_id, when)
        for source, ref in (("koito", "1"), ("lastfm", "2"), ("spotify", "3")):
            record(self.user, source, ref, when, "Artist", "Song")
            with self.subTest(source=source):
                self.assertFalse(Listen.objects.filter(deleted_at=None))

    def remembered(self, media):
        """Check that the removal of this title was noted."""
        self.assertTrue(Removed.objects.filter(user=self.user, item=media.item))

    def test_every_way_of_deleting_is_remembered(self):
        """Web, REST API, import report and merge all count as your hand."""
        for kind in [*TYPES, "season"]:
            with rolled_back(self, route="web", kind=kind):
                media = entry(self.user, kind, "9", "tmdb")
                self.delete_by_hand(media)
                self.remembered(media)
        api = {"HTTP_AUTHORIZATION": f"Bearer {self.user.token}"}
        movie = "/api/v1/media/movie/tmdb/9/"
        for route, url, kind in (
            ("api title", movie, "movie"),
            ("api one entry", movie + "history/{pk}/", "movie"),
            ("api season", "/api/v1/media/tv/tmdb/9/1/", "season"),
            ("api episode", "/api/v1/media/tv/tmdb/9/1/1/", "episode"),
        ):
            with rolled_back(self, route=route):
                if kind == "episode":
                    media = tracking.watch_episode(self.user, "9", "tmdb", 1, 1)
                else:
                    media = entry(self.user, kind, "9", "tmdb")
                reply = self.client.delete(url.format(pk=media.pk), **api)
                self.assertEqual(reply.status_code, 204)
                self.remembered(media)
        with rolled_back(self, route="import report"):
            media = entry(self.user, "movie", "9", "tmdb")
            run = self.user.importrun_set.create(
                source="mal", mode="new", created=[["movie", media.pk, "t"]]
            )
            self.client.post(
                reverse("import_remove", args=[run.pk]),
                {"model": "movie", "pk": media.pk},
            )
            self.remembered(media)
        with rolled_back(self, route="merge"):
            source = entry(self.user, "movie", "9", "tmdb")
            target = entry(self.user, "movie", "10", "tmdb")
            self.client.post(
                reverse("ml_item_merge"),
                {"item_id": source.item_id, "target": target.item_id},
            )
            self.remembered(source)

    def test_tracking_again_forgets_the_removal(self):
        """Adding a removed title by hand lets syncs keep it up to date again."""
        media = entry(self.user, "movie", "9", "tmdb")
        self.delete_by_hand(media)
        tracking.track_media(self.user, "movie", "9", "tmdb", {"status": "Planning"})
        self.assertFalse(Removed.objects.filter(user=self.user))
