"""Mirror the albums in a Navidrome server (Subsonic API) as Availability rows.

Auth is Navidrome's API key (apiKey parameter). Never retried on an auth error:
Navidrome locks out after 5 failures per 20 seconds.
"""

import logging

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from catalog.models import Kind, Work
from ownership.models import Availability

logger = logging.getLogger(__name__)

SYSTEM = "navidrome"
PAGE = 500
MAX_PAGES = 100  # 50,000 albums


def fetch_albums(get=requests.get):
    """Return every album: id, name, artist, year, play count."""
    albums, offset = [], 0
    for _ in range(MAX_PAGES):
        reply = get(
            f"{settings.NAVIDROME_URL.rstrip('/')}/rest/getAlbumList2",
            params={
                "type": "alphabeticalByName",
                "size": PAGE,
                "offset": offset,
                "apiKey": settings.NAVIDROME_API_KEY,
                "v": "1.16.1",
                "c": "MediaLedger",
                "f": "json",
            },
            timeout=settings.REQUEST_TIMEOUT,
        )
        reply.raise_for_status()
        body = reply.json().get("subsonic-response") or {}
        if body.get("status") != "ok":
            msg = (body.get("error") or {}).get("message", "Navidrome refused")
            raise ValueError(msg)
        page = (body.get("albumList2") or {}).get("album") or []
        albums.extend(page)
        if len(page) < PAGE:
            break
        offset += PAGE
    return albums


def mirror(user=None, albums=None):
    """Record each album on the server as available. Returns counts."""
    user = user or get_user_model().objects.order_by("id").first()
    albums = fetch_albums() if albums is None else albums
    started = timezone.now()
    created = matched = 0
    for album in albums:
        title = (album.get("name") or album.get("title") or "").strip()
        if not title or not album.get("id"):
            continue
        work = Work.objects.filter(kind=Kind.ALBUM, title__iexact=title).first()
        if work is None:
            work = Work.objects.create(kind=Kind.ALBUM, title=title)
            created += 1
        else:
            matched += 1
        Availability.objects.update_or_create(
            user=user,
            system=SYSTEM,
            system_item_id=str(album["id"]),
            defaults={"work": work, "last_seen": started},
        )
    removed = Availability.objects.filter(
        user=user, system=SYSTEM, last_seen__lt=started
    ).delete()[0]
    return {"created": created, "matched": matched, "removed": removed}
