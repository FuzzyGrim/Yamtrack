"""Heroic Games Launcher libraries, and Epic's legendary run on this server.

Heroic's own backends are legendary (Epic), heroic-gogdl (GOG) and nile (Amazon),
all GPL-3.0 Python programs; they run as subprocesses, never linked in. Heroic keeps
a JSON cache per store; the same file can be uploaded when it is not installed here.
"""

import json
import shutil
import subprocess

from django.conf import settings

from ownership.importers import parse_legendary

RUNNERS = {"legendary": "epic", "gog": "gog", "nile": "amazon"}


def parse_heroic(text):
    """Parse a Heroic library cache: a list or {"library": [...]} of games.

    Each game has app_name and title; runner (legendary, gog, nile) picks the store.
    """
    data = json.loads(text)
    # Epic and Amazon caches use "library", the GOG cache uses "games".
    if isinstance(data, dict):
        games = data.get("library") or data.get("games") or []
    else:
        games = data
    rows = []
    for game in games:
        title = game.get("title") or game.get("app_title")
        store = RUNNERS.get(game.get("runner", ""), game.get("store", ""))
        if title and store and game.get("app_name"):
            rows.append(
                {
                    "store": store,
                    "store_id": game["app_name"],
                    "title": title,
                    "image": game.get("art_square") or game.get("art_cover") or "",
                }
            )
    return rows


def run_legendary():
    """Run 'legendary list --json' on this server and parse the owned games."""
    command = (settings.ML_LEGENDARY_CMD or "legendary").split()
    if shutil.which(command[0]) is None:
        msg = "legendary is not installed on this server (set ML_LEGENDARY_CMD)"
        raise ValueError(msg)
    done = subprocess.run(  # noqa: S603
        [*command, "list", "--json"],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if done.returncode != 0:
        msg = f"legendary failed: {done.stderr[-300:]}"
        raise ValueError(msg)
    return parse_legendary(done.stdout)
