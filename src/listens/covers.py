"""Cover art from Navidrome (proxied, the key never reaches the browser) or the archive.

Navidrome comes first, then the Cover Art Archive through MusicBrainz.
"""

import requests
from django.conf import settings

UA = {"User-Agent": "MediaLedger (self-hosted)"}
TIMEOUT = 15
MIN_SCORE = 90
OK = 200


def borrow(release):
    """Take the cover from a twin: imports leave several copies of one album."""
    if release.cover_url or release.nav_id:
        return release
    twins = type(release).objects.filter(
        user_id=release.user_id, title__iexact=release.title
    )
    twin = twins.exclude(cover_url="").first() or twins.exclude(nav_id="").first()
    if twin:
        release.cover_url, release.nav_id = twin.cover_url, twin.nav_id
        release.save(update_fields=["cover_url", "nav_id"])
    return release


def configured():
    """Return True when a Navidrome address and some login are set."""
    login = settings.NAVIDROME_API_KEY or (
        settings.NAVIDROME_USER and settings.NAVIDROME_PASSWORD
    )
    return bool(settings.NAVIDROME_URL and login)


def auth_params():
    """Return the Subsonic login parameters: user and password, else the API key."""
    params = {"v": "1.16.1", "c": "MediaLedger", "f": "json"}
    if settings.NAVIDROME_USER and settings.NAVIDROME_PASSWORD:
        # Subsonic's hex-encoded password form: this is an internal docker hop,
        # and it avoids the MD5 token scheme.
        password = "enc:" + settings.NAVIDROME_PASSWORD.encode().hex()
        return params | {"u": settings.NAVIDROME_USER, "p": password}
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
    title = release.title.casefold()
    same = [
        a for a in found.get("album") or [] if (a.get("name") or "").casefold() == title
    ]

    def by_artist(album):
        who = (album.get("artist") or "").casefold()
        return not names or any(n in who or who in n for n in names)

    # Compilations list "Various Artists", so a lone exact title still counts.
    pick = next((a for a in same if by_artist(a)), None) or (
        same[0] if len(same) == 1 else None
    )
    if pick:
        release.nav_id = str(pick["id"])
        release.save(update_fields=["nav_id"])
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
