"""Game artwork from SteamGridDB (keyed API v2, Bearer auth).

Looks the game up by Steam app id when the work has one, else by title search, and
stores the best-scored grid URL as the work's image. A work that already has an
image is left alone unless force is set, so a hand-picked image survives.
"""

from urllib.parse import quote

import requests
from django.conf import settings

from catalog.models import ExternalId

BASE = "https://www.steamgriddb.com/api/v2"
TIMEOUT = 15


def _data(path, get):
    reply = get(
        f"{BASE}{path}",
        headers={"Authorization": f"Bearer {settings.STEAMGRIDDB_API_KEY}"},
        timeout=TIMEOUT,
    )
    reply.raise_for_status()
    body = reply.json()
    if not body.get("success", False):
        msg = "SteamGridDB returned no data"
        raise ValueError(msg)
    return body.get("data") or []


def fetch_grid(work, get=requests.get):
    """Return the best grid URL for a game work, or None when there is none."""
    if not settings.STEAMGRIDDB_API_KEY:
        msg = "STEAMGRIDDB_API_KEY is not set on the server"
        raise ValueError(msg)
    steam = ExternalId.objects.filter(work=work, namespace__startswith="steam").first()
    if steam:
        grids = _data(f"/grids/steam/{steam.value}", get)
    else:
        found = _data(f"/search/autocomplete/{quote(work.title, safe='')}", get)
        grids = _data(f"/grids/game/{found[0]['id']}", get) if found else []
    best = max(grids, key=lambda g: g.get("score", 0), default=None)
    return best["url"] if best else None


def apply_art(work, get=requests.get, *, force=False):
    """Set the work's image from SteamGridDB. Returns the URL used, or None."""
    if work.image and not force:
        return None
    url = fetch_grid(work, get)
    if url:
        work.image = url
        work.save(update_fields=["image"])
    return url
