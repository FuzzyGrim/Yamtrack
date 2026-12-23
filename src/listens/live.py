"""Everything playing right now, from every source, as one list.

Sources: players that push ListenBrainz playing_now (Lumae and scrobblers), Navidrome's
now playing list (Feishin, Symfonium and every other Subsonic player) and Jellyfin
sessions (episodes, films, music). A few seconds of cache keeps polling cheap.
"""

import re
import time

import requests
from django.conf import settings
from django.contrib.auth import get_user_model

from catalog.normalize import fold_text
from listens import covers, entities, games_live, live_sources, now
from listens.ingest import name_key
from listens.models import Track

TTL = 8
ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_cache = {"at": 0.0, "nav": [], "jf": []}
_first_seen = {}  # (server user, player, song) -> monotonic time first seen


def _pushed(user):
    """Items from players that submit playing_now to this server."""
    items = []
    for row in now.active(user):
        if row.client == "game":
            items.append(games_live.item(row, user))
            continue
        track = entities.find(Track, user, name_key(row.artist, row.track))
        cover = track.release_id if track else None
        items.append(
            {
                "kind": "music",
                "title": row.track,
                "sub": " - ".join(x for x in (row.artist, row.release) if x),
                "artist": row.artist,
                "album": row.release,
                "source": row.source or "Scrobbler",
                "via": "",
                "elapsed": now.progress(row)[0],
                "total": now.progress(row)[1],
                "playing": True,
                "owner": "",
                "art": f"/ml/now/art/cover/{cover}" if cover else "",
                "track_id": track.pk if track else None,
                "key": fold_text(f"{row.artist} {row.track}"),
            }
        )
    return items


def parse_map(text):
    """Turn "server_name:ml_name,..." into {folded server name: folded ml name}."""
    pairs = (p.split(":", 1) for p in (text or "").split(",") if ":" in p)
    return {fold_text(a): fold_text(b) for a, b in pairs if a.strip() and b.strip()}


def mine(user, owner, mapping):
    """Return True when a server user (owner) is this MediaLedger user.

    With no mapping, a lone MediaLedger account owns everything; with several
    accounts an unmapped player belongs to nobody, so nobody sees another's music.
    """
    if mapping:
        return mapping.get(fold_text(owner)) == fold_text(user.username)
    return get_user_model().objects.count() == 1


def clock(seconds):
    """Return seconds as m:ss, or h:mm:ss for long items."""
    minutes, sec = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"


def _navidrome_elapsed(item):
    """Estimate how far into a Navidrome track a player is.

    Navidrome only says when the play started in whole minutes, so remember when
    this player was first seen on this song and take the larger of the two.
    """
    now_s = time.monotonic()
    ident = (item["owner"], item["source"], item["key"])
    first = _first_seen.setdefault(ident, now_s - item.get("ago", 0))
    return max(now_s - first, item.get("ago", 0))


def finish(item):
    """Add elapsed, percent, remaining and a m:ss label to an item copy."""
    item = dict(item)
    total = item.get("total")
    if item["via"] == "Navidrome" and item.get("elapsed") is None:
        elapsed = _navidrome_elapsed(item)  # an older server that sends no position
    elif item["via"]:
        # The position was read when the cache filled; a playing source moved on.
        drift = time.monotonic() - _cache["at"] if item.get("playing") else 0
        elapsed = (item.get("elapsed") or 0) + drift * item.get("rate", 1)
    else:
        elapsed = item.get("elapsed") or 0
    if total:
        elapsed = min(elapsed, total)
        item["percent"] = round(100 * elapsed / total, 1)
        item["left"] = round(total - elapsed)
        item["label"] = f"{clock(elapsed)} / {clock(total)}"
    elif elapsed:
        item["label"] = clock(elapsed)
    return item


def items(user):
    """Return everything playing now for this user. Remote lookups are cached."""
    if time.monotonic() - _cache["at"] > TTL:
        _cache["nav"] = live_sources.navidrome_items()
        _cache["jf"] = live_sources.jellyfin_items()
        _cache["steam"] = live_sources.steam_items()
        _cache["at"] = time.monotonic()
        live_now = {(i["owner"], i["source"], i["key"]) for i in _cache["nav"]}
        for gone in set(_first_seen) - live_now:
            del _first_seen[gone]
    nav = [
        i
        for i in _cache["nav"]
        if mine(user, i["owner"], parse_map(settings.ML_NAVIDROME_USERS))
    ]
    jf = [
        i
        for i in _cache["jf"]
        if mine(user, i["owner"], parse_map(settings.ML_JELLYFIN_USERS))
    ]
    steam = [
        i
        for i in _cache.get("steam", [])
        if mine(user, i["owner"], parse_map(settings.ML_STEAM_USERS))
    ]
    seen = {i["key"] for i in nav}  # one song on one player counts once
    pushed = [i for i in _pushed(user) if i["key"] not in seen]
    # Whatever is actually playing comes before paused players.
    ordered = sorted([*nav, *pushed, *jf, *steam], key=lambda i: not i.get("playing"))
    return [finish(i) for i in ordered]


def art(kind, ident):
    """Fetch poster bytes for the proxy: (bytes, content_type) or None."""
    if not ID.fullmatch(ident or ""):
        return None
    try:
        if kind == "nd" and covers.configured():
            reply = covers.subsonic("getCoverArt", id=ident, size=400)
        elif kind == "jf" and settings.JELLYFIN_URL and settings.JELLYFIN_NOW_KEY:
            reply = requests.get(
                f"{settings.JELLYFIN_URL.rstrip('/')}/Items/{ident}/Images/Primary",
                params={"maxWidth": 400},
                headers=live_sources.jellyfin_headers(),
                timeout=live_sources.TIMEOUT,
            )
        else:
            return None
    except requests.RequestException:
        return None
    ctype = reply.headers.get("Content-Type", "")
    if reply.status_code != covers.OK or "image" not in ctype:
        return None
    return reply.content, ctype
