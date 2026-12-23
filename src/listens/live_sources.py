"""Remote sources of what is playing: Navidrome's list and Jellyfin sessions."""

import logging
import time

import requests
from django.conf import settings

from catalog.normalize import fold_text
from listens import covers

logger = logging.getLogger(__name__)

TIMEOUT = 6
TICKS_PER_SECOND = 10_000_000
STALE_MINUTES = 10
HIDE_USERS = ("svc-",)
KINDS = {"Episode": "tv", "Movie": "movie", "Audio": "music", "MusicVideo": "music"}


def _join(*parts):
    return " - ".join(p for p in parts if p)


def navidrome_items(get=None):
    """Return one item per Navidrome player (Feishin, Symfonium and so on)."""
    if not covers.configured():
        return []
    try:
        reply = (get or covers.subsonic)("getNowPlaying")
        reply.raise_for_status()
        body = reply.json().get("subsonic-response") or {}
        entries = (body.get("nowPlaying") or {}).get("entry") or []
    except (requests.RequestException, ValueError):
        logger.warning("Navidrome now playing unavailable")
        return []
    items = []
    for e in entries:
        who = e.get("username") or ""
        if who.startswith(HIDE_USERS) or (e.get("minutesAgo") or 0) > STALE_MINUTES:
            continue
        artist, title = e.get("artist") or "", e.get("title") or ""
        art = f"/ml/now/art/nd/{e['coverArt']}" if e.get("coverArt") else ""
        items.append(
            {
                "kind": "music",
                "title": title,
                "sub": _join(artist, e.get("album") or ""),
                "artist": artist,
                "album": e.get("album") or "",
                "source": e.get("playerName") or "Navidrome",
                "via": "Navidrome",
                "percent": None,
                "total": int(e.get("duration") or 0) or None,
                "ago": int(e.get("minutesAgo") or 0) * 60,
                "elapsed": _seconds(e.get("positionMs")),
                "rate": e.get("playbackRate") or 1,
                "playing": e.get("state", "playing") == "playing",
                "art": art,
                "track_id": None,
                "key": fold_text(f"{artist} {title}"),
                "owner": who,
            }
        )
    return items


def _seconds(millis):
    """Return milliseconds as whole seconds, or None when the server sent none."""
    return None if millis is None else int(millis) // 1000


def _jellyfin_item(s):
    """Turn one Jellyfin session into an item, or None when it plays nothing."""
    item = s.get("NowPlayingItem")
    if not isinstance(item, dict):
        return None
    play = s.get("PlayState") or {}
    total = item.get("RunTimeTicks") or 0
    percent = None
    if total:
        percent = min(100, round(100 * (play.get("PositionTicks") or 0) / total))
    secs = TICKS_PER_SECOND
    kind = KINDS.get(item.get("Type"), "video")
    series = item.get("SeriesName")
    artist = ""
    if kind == "tv" and series:
        number = f"S{item.get('ParentIndexNumber', '?')}E{item.get('IndexNumber', '?')}"
        title, sub = series, f"{number} {item.get('Name', '')}".strip()
    else:
        title = item.get("Name") or ""
        artist = " • ".join(item.get("Artists") or []) if kind == "music" else ""
        sub = ", ".join(item.get("Artists") or []) or str(
            item.get("ProductionYear") or ""
        )
    art_id = item.get("SeriesId") or item.get("AlbumId") or item.get("Id")
    return {
        "kind": kind,
        "title": title,
        "sub": sub,
        "artist": artist,
        "album": item.get("Album") or "" if artist else "",
        "source": s.get("DeviceName") or s.get("Client") or "Media server",
        "via": "Media server" + (" (paused)" if play.get("IsPaused") else ""),
        "percent": percent,
        "total": round(total / secs) or None,
        "elapsed": round((play.get("PositionTicks") or 0) / secs),
        "playing": not play.get("IsPaused"),
        "art": f"/ml/now/art/jf/{art_id}" if art_id else "",
        "track_id": None,
        "key": fold_text(f"{sub} {title}"),
        "owner": s.get("UserName") or "",
    }


def jellyfin_headers():
    """Return the auth header for the Jellyfin key used for reading sessions."""
    return {"Authorization": f'MediaBrowser Token="{settings.JELLYFIN_NOW_KEY}"'}


_steam_seen = {}


def steam_items(get=requests.get):
    """Return the games the Steam ids in ML_STEAM_USERS are playing right now."""
    ids = [
        p.split(":")[0].strip() for p in settings.ML_STEAM_USERS.split(",") if ":" in p
    ]
    if not (ids and settings.STEAM_API_KEY):
        return []
    try:
        reply = get(
            "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/",
            params={"key": settings.STEAM_API_KEY, "steamids": ",".join(ids)},
            timeout=TIMEOUT,
        )
        reply.raise_for_status()
        players = reply.json()["response"]["players"]
    except (requests.RequestException, ValueError, KeyError):
        logger.warning("Steam summaries unavailable")
        return []
    items, now = [], time.monotonic()
    for p in players:
        name, app_id = p.get("gameextrainfo"), p.get("gameid")
        if not name:
            _steam_seen.pop(p.get("steamid"), None)
            continue
        first = _steam_seen.setdefault(p["steamid"], (app_id, now))
        if first[0] != app_id:
            first = _steam_seen[p["steamid"]] = (app_id, now)
        items.append(
            {
                "kind": "game",
                "title": name,
                "sub": p.get("personaname", ""),
                "artist": "",
                "album": "",
                "source": "Steam",
                "via": "",
                "elapsed": int(now - first[1]),
                "total": None,
                "playing": True,
                "owner": p["steamid"],
                "art": f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
                "track_id": None,
                "key": f"steam {p['steamid']} {app_id}",
            }
        )
    return items


def jellyfin_items(get=requests.get):
    """Return what Jellyfin sessions are playing (episodes, films, music)."""
    if not (settings.JELLYFIN_URL and settings.JELLYFIN_NOW_KEY):
        return []
    try:
        reply = get(
            f"{settings.JELLYFIN_URL.rstrip('/')}/Sessions",
            headers=jellyfin_headers(),
            timeout=TIMEOUT,
        )
        reply.raise_for_status()
        sessions = reply.json()
    except (requests.RequestException, ValueError):
        logger.warning("Jellyfin sessions unavailable")
        return []
    found = [_jellyfin_item(s) for s in sessions if isinstance(s, dict)]
    return [i for i in found if i]
