"""Mirrors of Plex, Emby, Audiobookshelf and Komga: Availability only.

Written from each server's published API and tested against canned replies. None
of them has been run against a live server yet.
"""

import logging

import requests
from django.conf import settings
from django.utils import timezone

from catalog.models import BookDetail, ExternalId, Kind, Work
from ownership import jellyfin, navidrome
from ownership.models import Availability

logger = logging.getLogger(__name__)

PAGE = 200
MAX_PAGES = 500  # 100,000 titles per library
PLEX_TYPES = {"movie": "Movie", "show": "Series"}


def _base(name):
    return getattr(settings, name).rstrip("/")


def _json(reply):
    reply.raise_for_status()
    return reply.json()


def emby_items(get=requests.get):
    """Return Emby movies and series; the shape is the same as Jellyfin's."""
    reply = get(
        f"{_base('EMBY_URL').removesuffix('/emby')}/emby/Items",
        params={
            "Recursive": "true",
            "IncludeItemTypes": "Movie,Series",
            "Fields": "ProviderIds",
        },
        headers={"X-Emby-Token": settings.EMBY_API_KEY},
        timeout=settings.REQUEST_TIMEOUT,
    )
    return _json(reply).get("Items", [])


def _plex_item(row, kind):
    ids = dict(
        guid.get("id", "").split("://", 1)
        for guid in row.get("Guid") or []
        if "://" in guid.get("id", "")
    )
    return {
        "Id": str(row["ratingKey"]),
        "Type": kind,
        "ProviderIds": {"Tmdb": ids.get("tmdb")},
    }


def plex_items(get=requests.get):
    """Return Plex movies and shows in the Jellyfin item shape."""
    headers = {"X-Plex-Token": settings.PLEX_TOKEN, "Accept": "application/json"}

    def box(path, params=None, extra=None):
        reply = get(
            f"{_base('PLEX_URL')}{path}",
            params=params,
            headers={**headers, **(extra or {})},
            timeout=settings.REQUEST_TIMEOUT,
        )
        return _json(reply).get("MediaContainer") or {}

    items = []
    for section in box("/library/sections").get("Directory", []):
        kind = PLEX_TYPES.get(section.get("type"))
        if not kind:
            continue
        start = 0
        for _ in range(MAX_PAGES):
            page = box(
                f"/library/sections/{section['key']}/all",
                {"includeGuids": 1},
                {
                    "X-Plex-Container-Start": str(start),
                    "X-Plex-Container-Size": str(PAGE),
                },
            )
            rows = page.get("Metadata", [])
            items += [_plex_item(row, kind) for row in rows]
            start += len(rows)
            total = page.get("totalSize")
            if not rows or (start >= total if total else len(rows) < PAGE):
                break
    return items


def audiobookshelf_books(get=requests.get):
    """Return every book of every Audiobookshelf book library."""
    headers = {"Authorization": f"Bearer {settings.AUDIOBOOKSHELF_TOKEN}"}
    base = _base("AUDIOBOOKSHELF_URL")

    def call(path, params=None):
        return _json(
            get(
                f"{base}{path}",
                params=params,
                headers=headers,
                timeout=settings.REQUEST_TIMEOUT,
            )
        )

    books = []
    for library in call("/api/libraries").get("libraries", []):
        if library.get("mediaType") != "book":
            continue
        for page in range(MAX_PAGES):
            rows = call(
                f"/api/libraries/{library['id']}/items",
                {"limit": PAGE, "page": page},
            ).get("results", [])
            for row in rows:
                meta = (row.get("media") or {}).get("metadata") or {}
                books.append(
                    {
                        "id": row.get("id"),
                        "title": meta.get("title"),
                        "isbn": meta.get("isbn"),
                        "authors": meta.get("authorName"),
                    }
                )
            if len(rows) < PAGE:
                break
    return books


def komga_series(post=requests.post):
    """Return every Komga series."""
    series = []
    for page in range(MAX_PAGES):
        body = _json(
            post(
                f"{_base('KOMGA_URL')}/api/v1/series/list",
                params={"page": page, "size": PAGE},
                json={},
                headers={"X-API-Key": settings.KOMGA_API_KEY},
                timeout=settings.REQUEST_TIMEOUT,
            )
        )
        rows = body.get("content", [])
        series += [
            {
                "id": row.get("id"),
                "title": (row.get("metadata") or {}).get("title") or row.get("name"),
            }
            for row in rows
        ]
        if not rows or body.get("last", True):
            break
    return series


def _find(kind, title, isbn):
    if isbn:
        found = ExternalId.objects.filter(namespace="isbn", value=isbn).first()
        if found:
            return found.work
        detail = BookDetail.objects.filter(isbn=isbn).select_related("work").first()
        if detail:
            return detail.work
    # ponytail: exact title match; two books sharing a title need an ISBN
    return Work.objects.filter(kind=kind, title__iexact=title).first()


def record(user, system, kind, entries):
    """Record titles as available, matched by ISBN then title. Returns counts."""
    started = timezone.now()
    created = matched = 0
    for entry in entries:
        title = (entry.get("title") or "").strip()
        if not title or not entry.get("id"):
            continue
        isbn = str(entry.get("isbn") or "").replace("-", "").strip()
        work = _find(kind, title, isbn)
        if work is None:
            work = Work.objects.create(kind=kind, title=title)
            if kind == Kind.BOOK:
                BookDetail.objects.create(
                    work=work,
                    audiobook=True,
                    isbn=isbn[:20],
                    authors=(entry.get("authors") or "")[:500],
                )
            created += 1
        else:
            matched += 1
        Availability.objects.update_or_create(
            user=user,
            system=system,
            system_item_id=str(entry["id"]),
            defaults={"work": work, "last_seen": started},
        )
    removed = Availability.objects.filter(
        user=user, system=system, last_seen__lt=started
    ).delete()[0]
    return {"created": created, "matched": matched, "removed": removed}


def mirror_plex(user=None, items=None, **options):
    """Refresh what is on the Plex server."""
    items = plex_items() if items is None else items
    return jellyfin.mirror(items, user, system="plex", **options)


def mirror_emby(user=None, items=None, **options):
    """Refresh what is on the Emby server."""
    items = emby_items() if items is None else items
    return jellyfin.mirror(items, user, system="emby", **options)


def mirror_audiobookshelf(user=None, entries=None):
    """Refresh which audiobooks are on the Audiobookshelf server."""
    entries = audiobookshelf_books() if entries is None else entries
    user = user or jellyfin.target_user()
    return record(user, "audiobookshelf", Kind.BOOK, entries)


def mirror_komga(user=None, entries=None):
    """Refresh which series are on the Komga server."""
    entries = komga_series() if entries is None else entries
    user = user or jellyfin.target_user()
    return record(user, "komga", Kind.COMIC, entries)


# system -> (label, settings it needs)
SERVERS = {
    "jellyfin": ("Jellyfin", ("JELLYFIN_URL", "JELLYFIN_API_KEY")),
    "plex": ("Plex", ("PLEX_URL", "PLEX_TOKEN")),
    "emby": ("Emby", ("EMBY_URL", "EMBY_API_KEY")),
    "audiobookshelf": (
        "Audiobookshelf",
        ("AUDIOBOOKSHELF_URL", "AUDIOBOOKSHELF_TOKEN"),
    ),
    navidrome.SYSTEM: ("Navidrome", ("NAVIDROME_URL", "NAVIDROME_PASSWORD")),
    "komga": ("Komga", ("KOMGA_URL", "KOMGA_API_KEY")),
}


def configured(system):
    """Return whether every setting of a server has a value."""
    return all(getattr(settings, name) for name in SERVERS[system][1])
