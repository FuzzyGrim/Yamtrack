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
from listens import covers, live_sources, now
from listens.ingest import name_key
from listens.models import Track

TTL = 8
ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_cache = {"at": 0.0, "nav": [], "jf": []}


def _pushed(user):
    """Items from players that submit playing_now to this server."""
    items = []
    for row in now.active(user):
        track = Track.objects.filter(
            user=user, key=name_key(row.artist, row.track)
        ).first()
        cover = track.release_id if track else None
        items.append(
            {
                "kind": "music",
                "title": row.track,
                "sub": " - ".join(x for x in (row.artist, row.release) if x),
                "source": row.source or "Scrobbler",
                "via": "",
                "percent": now.progress(row)[2],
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


def items(user):
    """Return everything playing now for this user. Remote lookups are cached."""
    if time.monotonic() - _cache["at"] > TTL:
        _cache["nav"] = live_sources.navidrome_items()
        _cache["jf"] = live_sources.jellyfin_items()
        _cache["at"] = time.monotonic()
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
    seen = {i["key"] for i in nav}  # one song on one player counts once
    pushed = [i for i in _pushed(user) if i["key"] not in seen]
    return [*nav, *pushed, *jf]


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
