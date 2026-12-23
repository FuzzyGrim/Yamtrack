"""Koito's JSON models, built from the caller's own artists, albums and tracks."""

import uuid
from bisect import bisect_right

from django.db.models import Count, Min, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils.crypto import constant_time_compare, salted_hmac

from listens.models import Artist, Release, Track
from webapi.helpers import user_listens

IMAGE_SIZES = {
    "xs": "64x64",
    "small": "128x128",
    "medium": "300x300",
    "large": "640x640",
    "xl": "1000x1000",
}
IMAGE_KINDS = {"artists": 1, "albums": 2}
IMAGE_SALT = "webapi.image"
# Where a listen points for each kind of thing.
LINKS = {"artists": "song__artists", "albums": "song__release", "tracks": "song"}
VARIOUS = "various artists"


def _sign(head):
    """Return the 8 byte signature for the first half of an image uuid."""
    return salted_hmac(IMAGE_SALT, head, algorithm="sha256").digest()[:8]


def image_uuid(kind, pk):
    """Return the signed uuid for an artist or album image; nil when pk is None."""
    if not pk:
        return str(uuid.UUID(int=0))
    head = bytes([IMAGE_KINDS[kind]]) + pk.to_bytes(7, "big")
    return str(uuid.UUID(bytes=head + _sign(head)))


def parse_image_uuid(text):
    """Return (kind, pk) for a uuid made by image_uuid, or None."""
    try:
        raw = uuid.UUID(text).bytes
    except (ValueError, TypeError, AttributeError):
        return None
    kind = next((k for k, v in IMAGE_KINDS.items() if v == raw[0]), None)
    if kind is None or not constant_time_compare(raw[8:], _sign(raw[:8])):
        return None
    return kind, int.from_bytes(raw[1:8], "big")


def image_list(kind, pk):
    """Return Koito's ImageList for an artist or album."""
    name = image_uuid(kind, pk)
    return {key: f"/image/{name}/{size}.webp" for key, size in IMAGE_SIZES.items()}


def simple_artists(artists, primary=None):
    """Return Koito's SimpleArtist list, the primary artist first."""
    ordered = sorted(artists, key=lambda a: a.id != primary)
    return [{"id": a.id, "name": a.name} for a in ordered]


def listen_item(row):
    """Return one Koito Listen. Fetch with song and song__artists."""
    song = row.song
    return {
        "time": row.listened_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "track": {
            "id": song.id if song else 0,
            "title": song.title if song else row.track,
            "artists": simple_artists(song.artists.all(), song.primary_artist_id)
            if song
            else [{"id": 0, "name": row.artist}],
            "image": image_list("albums", song.release_id if song else None),
        },
    }


def day_counts(qs, tz):
    """Return {date: listens} for the days with listens, oldest first, in a zone."""
    rows = (
        qs.annotate(day=TruncDate("listened_at", tzinfo=tz))
        .values_list("day")
        .annotate(n=Count("id"))
        .order_by("day")
    )
    return dict(rows)


def totals(qs, kind):
    """Return {id: {n, ms, first}} for every thing of a kind heard in qs."""
    link = LINKS[kind]
    rows = (
        qs.filter(**{link + "__isnull": False})
        .values(link)
        .annotate(
            n=Count("id"),
            ms=Sum(Coalesce("song__duration_ms", "track_ms", 0)),
            first=Min("listened_at"),
        )
        .order_by()
    )
    return {row[link]: row for row in rows}


def ranks(counted):
    """Return {id: rank} by listen count; ties share a rank, as SQL RANK() does."""
    ordered = sorted(row["n"] for row in counted.values())
    size = len(ordered)
    return {
        pk: size - bisect_right(ordered, row["n"]) + 1 for pk, row in counted.items()
    }


def _artist(row):
    """Return the fields only an Artist has."""
    extra = getattr(row, "aliases", None) or []
    return {
        "name": row.name,
        "aliases": list(dict.fromkeys([row.name, *extra])),
        "image": image_list("artists", row.id),
    }


def _album(row):
    """Return the fields only an Album has."""
    artists = list(row.artists.all())
    return {
        "title": row.title,
        "image": image_list("albums", row.id),
        "artists": simple_artists(artists, row.primary_artist_id),
        "is_various_artists": any(a.name.casefold() == VARIOUS for a in artists),
    }


def _track(row):
    """Return the fields only a Track has."""
    return {
        "title": row.title,
        "artists": simple_artists(row.artists.all(), row.primary_artist_id),
        "duration": (row.duration_ms or 0) // 1000,
        "image": image_list("albums", row.release_id),
        "album_id": row.release_id or 0,
    }


KINDS = {
    "artists": (Artist, _artist, ()),
    "albums": (Release, _album, ("artists",)),
    "tracks": (Track, _track, ("artists",)),
}


def full_models(user, kind, ids, counted=None, all_time=None):
    """Return Koito's full models for the user's ids, in that order.

    counted (from totals) supplies listen_count and time_listened for a
    timeframe; without it they are all-time. Unknown or foreign ids are skipped.
    """
    model, fields, related = KINDS[kind]
    if all_time is None:
        all_time = totals(user_listens(user), kind)
    counted = all_time if counted is None else counted
    place = ranks(all_time)
    found = model.objects.filter(user=user).prefetch_related(*related).in_bulk(ids)
    items = []
    for pk in ids:
        if pk not in found:
            continue
        now, ever = counted.get(pk), all_time.get(pk)
        items.append(
            {
                "id": pk,
                "musicbrainz_id": found[pk].mbid or None,
                **fields(found[pk]),
                "listen_count": now["n"] if now else 0,
                "time_listened": now["ms"] // 1000 if now else 0,
                "first_listen": int(ever["first"].timestamp()) if ever else 0,
                "all_time_rank": place.get(pk, 0),
            }
        )
    return items


def ranked(user, kind, qs, offset, limit):
    """Return ([{item, rank}], total) for the most heard things in qs."""
    # ponytail: ranks in Python over every group; SQL RANK() if libraries grow huge.
    counted = totals(qs, kind)
    order = sorted(counted, key=lambda pk: (-counted[pk]["n"], pk))
    page = order[offset : offset + limit]
    place = ranks(counted)
    models = full_models(user, kind, page, counted)
    return [{"item": m, "rank": place[m["id"]]} for m in models], len(order)
