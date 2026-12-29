import json
from datetime import UTC, datetime
from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from app.models import Game, Item, MediaTypes, Sources, Status
from app.providers import services
from integrations.imports import helpers, vestigo

URL = "http://192.168.1.10:7720"


def make_game(game_id, title, **values):
    """Return a game as the Vestigo game list has it."""
    return {
        "id": game_id,
        "title": title,
        "status": "unset",
        "rating": None,
        "notes": None,
        "played": True,
        "minutes": 60,
        "recent_minutes": 0,
        "last_played_at": None,
        **values,
    }


def make_details(igdb_id=None, minutes=60, dates=None, entries=None):
    """Return the parts of a Vestigo game page the import reads."""
    return {
        "meta": {"igdb_id": igdb_id} if igdb_id else None,
        "entries": entries
        or [{"playtime_min": minutes, "excluded": False, "kind": "synced"}],
        "dates": dates or {},
    }


class FakeVestigo:
    """Answers requests like a Vestigo server."""

    def __init__(self, games, details, token=None):
        """Initialize the server with its games and the token it asks for."""
        self.games = games
        self.details = details
        self.token = token
        self.app = "vestigo"
        self.requests = []

    def get(self, url, params=None, headers=None, timeout=None, allow_redirects=True):  # noqa: FBT002
        """Answer a GET request."""
        self.requests.append((url, params, headers, timeout, allow_redirects))
        path = url.removeprefix(f"{URL}/api/v1")
        params = params or {}

        if path == "/health":
            return self._response(200, {"app": self.app})
        if self.token and headers.get("Authorization") != f"Bearer {self.token}":
            return self._response(401, {"error": "Unauthorized"})
        if path == "/games":
            start = params["offset"]
            return self._response(
                200,
                {
                    "total": len(self.games),
                    "items": self.games[start : start + params["limit"]],
                },
            )
        details = self.details.get(int(path.removeprefix("/games/")))
        if details is None:
            return self._response(404, {"error": "Not found"})
        return self._response(200, details)

    def _response(self, status_code, data):
        response = requests.Response()
        response.status_code = status_code
        response._content = json.dumps(data).encode()
        return response


def get_metadata(_media_type, media_id, _source):
    """Return the IGDB data of a game."""
    return {"title": f"IGDB {media_id}", "image": f"http://example.com/{media_id}.jpg"}


class ImportVestigo(TestCase):
    """Test importing games from Vestigo."""

    def setUp(self):
        """Create user for the tests."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

    def run_import(self, server, mode="new", token=None, search=()):
        """Import from a fake server, with the search results given by title."""
        search = dict(search)

        def search_igdb(_media_type, title, _page, **_kwargs):
            return {"results": search.get(title, [])}

        with (
            patch.object(services.session, "get", server.get),
            patch.object(services, "get_media_metadata", side_effect=get_metadata),
            patch.object(services, "search", side_effect=search_igdb),
        ):
            return vestigo.importer(URL, self.user, mode, token)

    def create_game(self, media_id, **values):
        """Create a game already tracked in Yamtrack."""
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title=f"Game {media_id}",
            image="http://example.com/image.jpg",
        )
        return Game.objects.create(item=item, user=self.user, **values)

    def get_game(self, media_id):
        """Return the game with an IGDB ID."""
        return Game.objects.get(user=self.user, item__media_id=media_id)

    def test_values(self):
        """Test that every value of a game is imported."""
        last_played = datetime(2026, 3, 9, 20, 30, tzinfo=UTC)
        server = FakeVestigo(
            [
                make_game(
                    1,
                    "Hades",
                    status="beaten",
                    rating=9.5,
                    notes="One more run",
                    last_played_at=int(last_played.timestamp() * 1000),
                ),
            ],
            {
                1: make_details(
                    100,
                    1234,
                    {"started": {"on": "2026-01-02"}, "beaten": {"on": "2026-03-04"}},
                ),
            },
        )

        counts, warnings = self.run_import(server)

        self.assertEqual(counts, {MediaTypes.GAME.value: 1})
        self.assertEqual(warnings, "")
        game = self.get_game("100")
        self.assertEqual(game.item.title, "IGDB 100")
        self.assertEqual(game.item.image, "http://example.com/100.jpg")
        self.assertEqual(game.status, Status.COMPLETED.value)
        self.assertEqual(float(game.score), 9.5)
        self.assertEqual(game.progress, 1234)
        self.assertEqual(game.notes, "One more run")
        zone = timezone.get_current_timezone()
        self.assertEqual(game.start_date, datetime(2026, 1, 2, tzinfo=zone))
        self.assertEqual(game.end_date, datetime(2026, 3, 4, tzinfo=zone))
        self.assertEqual(game.history.get().history_date, last_played)

    def test_statuses(self):
        """Test the Yamtrack status of each Vestigo status."""
        cases = [
            ({"status": "playing"}, Status.IN_PROGRESS),
            ({"status": "paused"}, Status.PAUSED),
            ({"status": "beaten"}, Status.COMPLETED),
            ({"status": "completed"}, Status.COMPLETED),
            ({"status": "dropped"}, Status.DROPPED),
            ({"status": "backlog", "played": False, "minutes": 0}, Status.PLANNING),
            ({"status": "wishlist", "played": False, "minutes": 0}, Status.PLANNING),
            ({"recent_minutes": 5}, Status.IN_PROGRESS),
            ({}, Status.PAUSED),
            # A console that reports achievements but no time
            ({"played": True, "minutes": 0}, Status.PAUSED),
            ({"played": False, "minutes": 0}, None),
        ]
        server = FakeVestigo(
            [
                make_game(i, f"Game {i}", **values)
                for i, (values, _) in enumerate(cases)
            ],
            {i: make_details(100 + i) for i in range(len(cases))},
        )

        self.run_import(server)

        for i, (values, status) in enumerate(cases):
            with self.subTest(values):
                game = Game.objects.filter(item__media_id=str(100 + i)).first()
                self.assertEqual(game.status if game else None, status)

    def test_playtime_leaves_out_guesses_and_excluded_copies(self):
        """Test that only the playtime that counts and was reported is imported."""
        server = FakeVestigo(
            [make_game(1, "Hades")],
            {
                1: make_details(
                    100,
                    entries=[
                        {"playtime_min": 100, "excluded": False, "kind": "synced"},
                        {"playtime_min": 20, "excluded": False, "kind": "manual"},
                        {"playtime_min": 400, "excluded": True, "kind": "synced"},
                        {"playtime_min": 800, "excluded": False, "kind": "assumed"},
                        {"playtime_min": None, "excluded": False, "kind": "synced"},
                    ],
                ),
            },
        )

        self.run_import(server)

        self.assertEqual(self.get_game("100").progress, 120)

    def test_dates_that_are_guesses_are_not_imported(self):
        """Test that only set dates and the last achievement are imported."""
        guess = {
            "started": {"on": None, "clue": {"on": "2026-01-01", "from": "first_play"}},
            "beaten": {"on": None, "clue": {"on": "2026-02-01", "from": "last_play"}},
            "completed": {
                "on": None,
                "clue": {"on": "2026-03-01", "from": "achievements"},
            },
        }
        server = FakeVestigo(
            [
                make_game(1, "Beaten", status="beaten"),
                make_game(2, "Completed", status="completed"),
                make_game(3, "By year", status="beaten"),
                make_game(4, "Dropped", status="dropped"),
            ],
            {
                1: make_details(100, dates=guess),
                2: make_details(200, dates=guess),
                3: make_details(
                    300,
                    dates={"started": {"on": "2004"}, "beaten": {"on": "2004-06"}},
                ),
                4: make_details(400, dates={"beaten": {"on": "2026-02-01"}}),
            },
        )

        self.run_import(server)

        for media_id in ("100", "300", "400"):
            with self.subTest(media_id):
                game = self.get_game(media_id)
                self.assertIsNone(game.start_date)
                self.assertIsNone(game.end_date)
        completed = self.get_game("200")
        self.assertIsNone(completed.start_date)
        self.assertEqual(completed.end_date.date().isoformat(), "2026-03-01")

    def test_matches_by_title_without_an_igdb_id(self):
        """Test the title search for games Vestigo has no IGDB ID for."""
        server = FakeVestigo(
            [make_game(1, "Celeste"), make_game(2, "Unknown")],
            {1: make_details(), 2: make_details()},
        )
        result = {
            "media_id": 500,
            "title": "Celeste",
            "image": "http://example.com/500.jpg",
        }

        counts, warnings = self.run_import(server, search={"Celeste": [result]})

        self.assertEqual(counts, {MediaTypes.GAME.value: 1})
        self.assertEqual(self.get_game("500").item.title, "Celeste")
        self.assertIn("Unknown: Couldn't find a match", warnings)

    def test_igdb_id_that_no_longer_exists(self):
        """Test that a game IGDB removed is searched by title."""
        server = FakeVestigo([make_game(1, "Celeste")], {1: make_details(100)})
        result = {
            "media_id": 500,
            "title": "Celeste",
            "image": "http://example.com/500.jpg",
        }

        def not_found(_media_type, media_id, _source):
            services.raise_not_found_error(Sources.IGDB.value, media_id, "game")

        with (
            patch.object(services.session, "get", server.get),
            patch.object(services, "get_media_metadata", side_effect=not_found),
            patch.object(services, "search", return_value={"results": [result]}),
        ):
            vestigo.importer(URL, self.user, "new")

        self.assertEqual(Game.objects.get().item.media_id, "500")

    def test_two_copies_of_the_same_game(self):
        """Test that the copy played the most is imported."""
        server = FakeVestigo(
            [make_game(1, "ELDEN RING"), make_game(2, "ELDEN RING (PS5)")],
            {1: make_details(100, 50), 2: make_details(100, 70)},
        )

        counts, warnings = self.run_import(server)

        self.assertEqual(counts, {MediaTypes.GAME.value: 1})
        self.assertEqual(self.get_game("100").progress, 70)
        self.assertEqual(
            warnings,
            "ELDEN RING: Same game in Internet Game Database as "
            "ELDEN RING (PS5), not imported",
        )

    def test_new_mode_keeps_what_yamtrack_has(self):
        """Test that existing games only get what they are missing."""
        self.create_game(
            "100", status=Status.DROPPED.value, score=3, progress=500, notes="Mine"
        )
        self.create_game("200", status=Status.PLANNING.value)
        self.create_game("300", status=Status.PLANNING.value)
        values = {"rating": 9, "notes": "Vestigo"}
        server = FakeVestigo(
            [
                make_game(1, "Kept", status="beaten", **values),
                make_game(2, "Filled", status="beaten", **values),
                make_game(3, "Not lately", **values),
            ],
            {
                1: make_details(100, 60),
                2: make_details(200, 60, {"beaten": {"on": "2026-03-04"}}),
                3: make_details(300, 60),
            },
        )

        counts, _ = self.run_import(server)

        self.assertEqual(counts, {MediaTypes.GAME.value: 2})
        kept = self.get_game("100")
        self.assertEqual(kept.status, Status.DROPPED.value)
        self.assertEqual((kept.score, kept.progress, kept.notes), (3, 500, "Mine"))
        filled = self.get_game("200")
        self.assertEqual(filled.status, Status.COMPLETED.value)
        self.assertEqual(
            (filled.score, filled.progress, filled.notes), (9, 60, "Vestigo")
        )
        self.assertIsNotNone(filled.end_date)
        self.assertEqual(self.get_game("300").status, Status.PAUSED.value)

        # A second run has nothing left to do
        counts, _ = self.run_import(server)
        self.assertEqual(counts, {})

    def test_overwrite_mode(self):
        """Test that existing games are replaced."""
        self.create_game(
            "100", status=Status.DROPPED.value, score=3, progress=500, notes="Mine"
        )
        self.create_game("999", status=Status.PLANNING.value)
        server = FakeVestigo(
            [make_game(1, "Hades", status="playing", rating=9)],
            {1: make_details(100, 60)},
        )

        self.run_import(server, mode="overwrite")

        game = self.get_game("100")
        self.assertEqual(game.status, Status.IN_PROGRESS.value)
        self.assertEqual((game.score, game.progress, game.notes), (9, 60, ""))
        # Games Vestigo doesn't have are left alone
        self.assertTrue(Game.objects.filter(item__media_id="999").exists())

    @patch.object(vestigo, "PAGE_SIZE", 2)
    def test_reads_every_page(self):
        """Test a library longer than a page."""
        server = FakeVestigo(
            [make_game(i, f"Game {i}") for i in range(5)],
            {i: make_details(100 + i) for i in range(5)},
        )

        counts, _ = self.run_import(server)

        self.assertEqual(counts, {MediaTypes.GAME.value: 5})
        offsets = [r[1]["offset"] for r in server.requests if r[0].endswith("/games")]
        self.assertEqual(offsets, [0, 2, 4])

    def test_empty_library(self):
        """Test a Vestigo server without games."""
        self.assertEqual(self.run_import(FakeVestigo([], {})), ({}, ""))

    def test_token(self):
        """Test that the token is sent, and only to the address given."""
        server = FakeVestigo([make_game(1, "Hades")], {1: make_details(100)}, "vg_1")

        counts, _ = self.run_import(server, token=helpers.encrypt("vg_1"))

        self.assertEqual(counts, {MediaTypes.GAME.value: 1})
        for url, _params, _headers, timeout, allow_redirects in server.requests:
            self.assertTrue(url.startswith(f"{URL}/api/v1/"))
            self.assertIsNotNone(timeout)
            self.assertFalse(allow_redirects)

    def test_wrong_token(self):
        """Test the message when the token is missing or not accepted."""
        server = FakeVestigo([], {}, "vg_1")
        for token in (None, helpers.encrypt("wrong")):
            with (
                self.subTest(token),
                self.assertRaisesMessage(helpers.MediaImportError, "API token"),
            ):
                self.run_import(server, token=token)

    def test_not_a_vestigo_server(self):
        """Test the message when something else answers, or nothing does."""
        message = f"{URL} did not answer as a Vestigo server"

        other_app = FakeVestigo([], {})
        other_app.app = "other"
        with self.assertRaisesMessage(helpers.MediaImportError, message):
            self.run_import(other_app)

        redirect = requests.Response()
        redirect.status_code = 302
        redirect._content = b""
        web_page = requests.Response()
        web_page.status_code = 200
        web_page._content = b"<html></html>"
        list_answer = requests.Response()
        list_answer.status_code = 200
        list_answer._content = b"[]"
        for answer in (
            {"return_value": redirect},
            {"return_value": web_page},
            {"return_value": list_answer},
            {"side_effect": requests.ConnectionError},
            {"side_effect": requests.Timeout},
        ):
            with (
                self.subTest(answer),
                patch.object(services.session, "get", **answer),
                self.assertRaisesMessage(helpers.MediaImportError, message),
            ):
                vestigo.importer(URL, self.user, "new")

    def test_game_that_cannot_be_read(self):
        """Test that one failure is skipped and a dead server stops the import."""
        server = FakeVestigo(
            [make_game(1, "Broken"), make_game(2, "Hades")],
            {2: make_details(100)},
        )
        counts, warnings = self.run_import(server)
        self.assertEqual(counts, {MediaTypes.GAME.value: 1})
        self.assertEqual(warnings, "Broken: Couldn't be read from Vestigo")

        Game.objects.all().delete()
        server = FakeVestigo([make_game(i, f"Game {i}") for i in range(4)], {})
        with self.assertRaises(helpers.MediaImportError):
            self.run_import(server)

    def test_clean_url(self):
        """Test the addresses that are accepted."""
        for url in (URL, f" {URL}/ ", f"{URL}/settings#tokens"):
            with self.subTest(url):
                self.assertEqual(vestigo.clean_url(url), URL)
        self.assertEqual(
            vestigo.clean_url("https://games.example.com"),
            "https://games.example.com",
        )
        for url in (
            "",
            "192.168.1.10:7720",
            "ftp://192.168.1.10",
            "file:///etc/passwd",
            "http://",
            "http://host:port",
            "http://user:pass@host",
            "http://[::1",
        ):
            with self.subTest(url), self.assertRaises(helpers.MediaImportError):
                vestigo.clean_url(url)


class ImportVestigoView(TestCase):
    """Test the view that starts a Vestigo import."""

    def setUp(self):
        """Create user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)
        self.data = {
            "url": f"{URL}/",
            "token": "vg_1",
            "mode": "new",
            "frequency": "once",
            "time": "04:00",
        }

    def post(self, **values):
        """Send the form."""
        return self.client.post(reverse("import_vestigo"), {**self.data, **values})

    @patch("integrations.views.tasks.import_vestigo.delay")
    def test_import_once(self, mock_task):
        """Test that the import is queued with an encrypted token."""
        response = self.post()

        self.assertRedirects(response, reverse("import_data"))
        kwargs = mock_task.call_args.kwargs
        self.assertEqual(kwargs["username"], URL)
        self.assertEqual(kwargs["user_id"], self.user.id)
        self.assertEqual(kwargs["mode"], "new")
        self.assertNotIn("vg_1", kwargs["token"])
        self.assertEqual(helpers.decrypt(kwargs["token"]), "vg_1")

    @patch("integrations.views.tasks.import_vestigo.delay")
    def test_import_without_token(self, mock_task):
        """Test a Vestigo server without a password."""
        del self.data["token"]

        self.post()

        self.assertIsNone(mock_task.call_args.kwargs["token"])

    def test_schedule(self):
        """Test that a daily import is scheduled and listed."""
        self.post(frequency="daily")

        task = PeriodicTask.objects.get(task="Import from Vestigo")
        kwargs = json.loads(task.kwargs)
        self.assertEqual(kwargs["username"], URL)
        self.assertEqual(helpers.decrypt(kwargs["token"]), "vg_1")
        schedule = self.user.get_import_tasks()["schedules"][0]
        self.assertEqual(schedule["source"], "vestigo")
        self.assertEqual(schedule["username"], URL)

    @patch("integrations.views.tasks.import_vestigo.delay")
    def test_invalid_address(self, mock_task):
        """Test that a wrong address is reported before queuing anything."""
        response = self.post(url="192.168.1.10:7720")

        mock_task.assert_not_called()
        self.assertIn(
            "Enter the Vestigo server address",
            str(next(iter(get_messages(response.wsgi_request)))),
        )
