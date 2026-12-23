"""Loved songs and playlists between MediaLedger and Navidrome (Subsonic API).

Loved songs are only ever added on either side, never removed.
"""

from datetime import datetime, time, timedelta

from django.db.models import Count, Max
from django.utils import timezone

from catalog.normalize import fold_text
from listens import covers
from listens.ingest import name_key
from listens.models import Listen, Take, Track

PLAYLIST_MAX = 200  # song ids travel in the address


def _call(path, **params):
    reply = covers.subsonic(path, **params)
    reply.raise_for_status()
    body = reply.json().get("subsonic-response") or {}
    if body.get("status") != "ok":
        msg = (body.get("error") or {}).get("message", "Navidrome refused")
        raise ValueError(msg)
    return body


def song_id(artist, title):
    """Return the Navidrome id of a song with this title and a shared artist."""
    found = _call("search3", query=title, songCount=20, artistCount=0, albumCount=0)
    who = fold_text(artist)
    for song in (found.get("searchResult3") or {}).get("song") or []:
        other = fold_text(song.get("artist", ""))
        if fold_text(song.get("title", "")) == fold_text(title) and (
            other and (other in who or who in other)
        ):
            return str(song["id"])
    return None


def starred():
    """Return the songs starred in Navidrome."""
    return (_call("getStarred2").get("starred2") or {}).get("song") or []


def pull_loved(user):
    """Mark starred songs you have played as loved. Returns how many became so."""
    made = 0
    for song in starred():
        key = name_key(song.get("artist", ""), song.get("title", ""))
        track = Track.objects.filter(user=user, key=key).first()
        if track is None:
            continue
        take, created = Take.objects.get_or_create(user=user, track=track)
        if created or not take.loved:
            # update() so this does not bounce back out as a new love
            Take.objects.filter(pk=take.pk).update(loved=True)
            made += 1
    return made


def push_loved(user):
    """Star your loved songs in Navidrome. Returns how many were starred."""
    done = {name_key(s.get("artist", ""), s.get("title", "")) for s in starred()}
    made = 0
    for take in Take.objects.filter(
        user=user, loved=True, track__isnull=False
    ).select_related("track"):
        if take.track.key in done:
            continue
        found = song_id(take.track.artist_text, take.track.title)
        if found:
            _call("star", id=found)
            made += 1
    return made


def sync_loved(user, direction):
    """Run the chosen direction: off, pull, push or both."""
    result = {}
    if not covers.configured():
        return result
    if direction in ("pull", "both"):
        result["pulled"] = pull_loved(user)
    if direction in ("push", "both"):
        result["pushed"] = push_loved(user)
    return result


def make_playlist(user, name, start, end, order="plays", limit=50):
    """Create a Navidrome playlist from the songs played between two dates.

    order is "plays" (most played first) or "time" (order of last play).
    Returns (songs added, songs Navidrome does not have).
    """
    zone = timezone.get_current_timezone()
    rows = (
        Listen.objects.filter(
            user=user,
            deleted_at=None,
            listened_at__gte=datetime.combine(start, time.min, zone),
            listened_at__lt=datetime.combine(end + timedelta(days=1), time.min, zone),
        )
        .values("name_key")
        .annotate(
            plays=Count("id"),
            last=Max("listened_at"),
            artist=Max("artist"),
            track=Max("track"),
        )
        .order_by(*(("-plays", "-last") if order == "plays" else ("last",)))
    )
    ids, missing = [], 0
    for row in rows[: min(limit, PLAYLIST_MAX)]:
        found = song_id(row["artist"], row["track"])
        if found:
            ids.append(found)
        else:
            missing += 1
    if ids:
        _call("createPlaylist", name=name, songId=ids)
    return len(ids), missing
