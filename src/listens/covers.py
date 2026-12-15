"""Cover art from Navidrome (proxied, the key never reaches the browser) or the archive.

Navidrome comes first, then the Cover Art Archive through MusicBrainz.
"""

import hashlib
import secrets

import requests
from django.conf import settings

UA = {"User-Agent": "MediaLedger (self-hosted)"}
TIMEOUT = 15
MIN_SCORE = 90
OK = 200


def configured():
    """Return True when a Navidrome address and some login are set."""
    login = settings.NAVIDROME_API_KEY or (
        settings.NAVIDROME_USER and settings.NAVIDROME_PASSWORD
    )
    return bool(settings.NAVIDROME_URL and login)


def auth_params():
    """Return the Subsonic login parameters: a salted token, else the API key."""
    params = {"v": "1.16.1", "c": "MediaLedger", "f": "json"}
    if settings.NAVIDROME_USER and settings.NAVIDROME_PASSWORD:
        salt = secrets.token_hex(6)
        token = hashlib.md5(  # noqa: S324 - the Subsonic token scheme requires MD5
            (settings.NAVIDROME_PASSWORD + salt).encode()
        ).hexdigest()
        return params | {"u": settings.NAVIDROME_USER, "t": token, "s": salt}
    return params | {"apiKey": settings.NAVIDROME_API_KEY}


def subsonic(path, **params):
    """Call a Subsonic endpoint on Navidrome with the configured login."""
    base = settings.NAVIDROME_URL.rstrip("/")
    return requests.get(
        f"{base}/rest/{path}", params=params | auth_params(), timeout=TIMEOUT
    )


def navidrome_id(release, get=None):
    """Find and store the Navidrome album id for a release, by title."""
    if release.nav_id or not configured():
        return release.nav_id
    reply = (get or subsonic)("search3", query=release.title, albumCount=10, f="json")
    reply.raise_for_status()
    found = (reply.json().get("subsonic-response") or {}).get("searchResult3") or {}
    names = {a.name.casefold() for a in release.artists.all()}
    for album in found.get("album") or []:
        same = (album.get("name") or "").casefold() == release.title.casefold()
        who = (album.get("artist") or "").casefold()
        if same and (not names or any(n in who or who in n for n in names)):
            release.nav_id = str(album["id"])
            release.save(update_fields=["nav_id"])
            break
    return release.nav_id


def navidrome_image(release, get=None):
    """Return (bytes, content_type) of the album cover from Navidrome, or None."""
    if not navidrome_id(release, get):
        return None
    reply = (get or subsonic)("getCoverArt", id=release.nav_id, size=500)
    if reply.status_code != OK or "image" not in reply.headers.get("Content-Type", ""):
        return None
    return reply.content, reply.headers["Content-Type"]


def archive_url(release, get=requests.get):
    """Return the Cover Art Archive front image URL for the album, or ''."""
    first = release.artists.first()
    query = f'releasegroup:"{release.title}"'
    if first:
        query += f' AND artist:"{first.name}"'
    reply = get(
        "https://musicbrainz.org/ws/2/release-group",
        params={"query": query, "fmt": "json", "limit": 1},
        headers=UA,
        timeout=TIMEOUT,
    )
    reply.raise_for_status()
    groups = reply.json().get("release-groups") or []
    if not groups or groups[0].get("score", 0) < MIN_SCORE:
        return ""
    mbid = groups[0]["id"]
    release.mbid = release.mbid or mbid
    return f"https://coverartarchive.org/release-group/{mbid}/front-500"
