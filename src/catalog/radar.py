"""New and coming releases of the creators a user follows."""

import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from app.providers import services
from catalog.models import Credit, Work

logger = logging.getLogger(__name__)

PAST_DAYS = 90
YEAR_LEN = 4  # a date that is only a year
CACHE_SECONDS = 60 * 60 * 24
TMDB = "https://api.themoviedb.org/3"
# jobs that make something "theirs"; producer and cameo credits are noise
JOBS = {"Director", "Creator", "Writer", "Screenplay", "Series Director"}
UA = {"User-Agent": "MediaLedger (self-hosted)"}


def _screen(name, _since):
    """Films and shows of a director or creator, from TMDB."""
    if not settings.TMDB_API:
        return []
    params = {"api_key": settings.TMDB_API}
    people = services.api_request(
        "tmdb", "GET", f"{TMDB}/search/person", params={**params, "query": name}
    )["results"]
    if not people:
        return []
    credits_ = services.api_request(
        "tmdb",
        "GET",
        f"{TMDB}/person/{people[0]['id']}/combined_credits",
        params=params,
    )
    return [
        (
            row.get("title") or row.get("name"),
            row.get("release_date") or row.get("first_air_date") or "",
            "movie" if row.get("media_type") == "movie" else "show",
            f"https://www.themoviedb.org/{row['media_type']}/{row['id']}",
        )
        for row in credits_.get("crew", [])
        if row.get("job") in JOBS
    ]


def _books(name, since):
    """Books of an author, from Open Library (it only knows the year)."""
    found = services.api_request(
        "openlibrary",
        "GET",
        "https://openlibrary.org/search.json",
        params={
            "author": name,
            "sort": "new",
            "limit": 20,
            "fields": "key,title,first_publish_year",
        },
        headers=UA,
    )["docs"]
    return [
        (
            row["title"],
            str(row["first_publish_year"]),
            "book",
            f"https://openlibrary.org{row['key']}",
        )
        for row in found
        if row.get("first_publish_year", 0) >= since.year
    ]


def _albums(name, since):
    """Albums and singles of an artist, from MusicBrainz."""
    quoted = name.replace('"', " ")
    found = services.api_request(
        "musicbrainz",
        "GET",
        "https://musicbrainz.org/ws/2/release-group",
        params={
            "query": f'artist:"{quoted}" AND firstreleasedate:[{since} TO *]',
            "fmt": "json",
            "limit": 20,
        },
        headers=UA,
    )["release-groups"]
    return [
        (
            row["title"],
            row.get("first-release-date", ""),
            "album",
            f"https://musicbrainz.org/release-group/{row['id']}",
        )
        for row in found
    ]


SOURCES = {
    "director": _screen,
    "creator": _screen,
    "author": _books,
    "artist": _albums,
}


def _roles(user, key):
    from listens.models import Artist  # noqa: PLC0415

    roles = set(Credit.objects.filter(key=key).values_list("role", flat=True))
    if Artist.objects.filter(user=user, key=key).exists():
        roles.add("artist")
    return roles


def _outside(user, follow, since):
    """Ask the providers, once a day per creator. A failed one is asked again."""
    cache_key = f"ml_radar:{user.pk}:{follow.pk}"
    rows = cache.get(cache_key)
    if rows is not None:
        return rows, True
    rows, ok = [], True
    for source in {SOURCES[r] for r in _roles(user, follow.key) if r in SOURCES}:
        try:
            rows += source(follow.name, since)
        except (
            services.ProviderAPIError,
            requests.RequestException,
            KeyError,
            ValueError,
        ):
            logger.info("Release radar: %s failed for %s", source.__name__, follow.name)
            ok = False
    if ok:
        cache.set(cache_key, rows, CACHE_SECONDS)
    return rows, ok


def releases(user, follows):
    """Return (rows newest first, names that could not be checked).

    ponytail: asks the providers while the page loads (cached a day); make it a
    nightly job once someone follows dozens of creators.
    """
    today = timezone.localdate()
    since = today - timedelta(days=PAST_DAYS)
    rows, failed, seen = [], [], set()
    for follow in follows:
        local = [
            (w.title, str(w.first_release_date), w.kind, "", w.pk)
            for w in Work.objects.filter(
                credits__key=follow.key, first_release_date__gte=since
            ).distinct()
        ]
        outside, ok = _outside(user, follow, since)
        if not ok:
            failed.append(follow.name)
        for title, date, kind, url, *work in [*local, *outside]:
            # a bare year cannot be compared by day, only by year
            recent = date >= (
                since.isoformat() if len(date) > YEAR_LEN else str(since.year)
            )
            mark = (follow.key, (title or "").casefold())
            if not title or not date or not recent or mark in seen:
                continue
            seen.add(mark)
            rows.append(
                {
                    "title": title,
                    "date": date,
                    "kind": kind,
                    "url": url,
                    "work_id": work[0] if work else None,
                    "by": follow.name,
                    "coming": date > today.isoformat(),
                }
            )
    return sorted(rows, key=lambda r: r["date"], reverse=True), failed
