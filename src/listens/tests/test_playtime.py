import importlib.util
import json
import os
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from simple_history.utils import bulk_create_with_history

from app.activity import recent
from app.models import Game, Item
from listens import playtime
from listens.models import NowPlaying

WATCHER = Path(settings.BASE_DIR).parent / "tools" / "ml-game-watcher.py"


def watcher():
    """Load the watcher script, whose name is not importable."""
    spec = importlib.util.spec_from_file_location("ml_watcher", WATCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PlaytimeTests(TestCase):
    """A finished session counts as playtime and shows as activity."""

    def setUp(self):
        """Track one game."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source="igdb",
            media_type="game",
            title="Skyrim: Special Edition",
            image="x",
        )
        bulk_create_with_history(
            [Game(user=self.user, item=item, status="In progress")], Game
        )
        self.game = Game.objects.get()

    def test_session_adds_minutes_once(self):
        """Closing a row credits the game and Home lists the play, not the rating."""
        now = timezone.now()
        row = NowPlaying.objects.create(
            user=self.user,
            source="game:This PC",
            artist="",
            track="Skyrim",
            client="game",
            started_at=now - timedelta(minutes=30),
        )

        playtime.close(row, now)
        playtime.close(row, now)

        self.game.refresh_from_db()
        self.assertEqual(self.game.progress, 30)
        self.game.score = 9
        self.game.save()
        lines = [c["description"] for e in recent(self.user) for c in e["changes"]]
        self.assertTrue(any("playtime" in line for line in lines), lines)
        self.assertFalse(any("Rat" in line for line in lines), lines)

    def test_heroic_log_gives_running_games(self):
        """A launch is running until Heroic lifts its blockers or saves the time."""
        module = watcher()
        now = time.mktime((2026, 12, 22, 20, 0, 0, 0, 0, -1))
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder, "heroic.log")
            log.write_text(
                # yesterday's game: its clock is later than the newest line
                "(23:10:00) [INFO]:    [Backend]:  Launching Old Game (c)\n"
                "(23:30:00) [INFO]:  [Backend]:  Stopping Power Saver Blocker\n"
                "(19:00:00) [INFO]:    [Backend]:  Launching Done Game (a)\n"
                "(19:30:00) [INFO]:    [Backend]:  Launching Live (custom) (b)\n"
            )
            os.utime(log, (now - 1800, now - 1800))
            store = Path(folder, "timestamp.json")
            closed = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - 60))
            store.write_text(json.dumps({"a": {"lastPlayed": closed}}))

            found = module.heroic_sessions([(str(log), str(store))])

        self.assertEqual(found, {"Live (custom)": now - 1800})
