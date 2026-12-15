"""What is playing right now, from ListenBrainz playing_now submissions."""

from datetime import timedelta

from django.utils import timezone

from listens.models import NowPlaying

GRACE = timedelta(seconds=60)
UNKNOWN_LENGTH = timedelta(minutes=8)
MAX_MS = 86_400_000


def store(user, payload, client=""):
    """Remember the first playing_now item. Returns the row or None."""
    try:
        meta = payload[0]["track_metadata"]
        artist, track = meta["artist_name"], meta["track_name"]
    except (IndexError, KeyError, TypeError):
        return None
    if (
        not isinstance(artist, str)
        or not isinstance(track, str)
        or not artist
        or not track
    ):
        return None
    info = meta.get("additional_info") or {}
    ms = info.get("duration_ms")
    if ms is None and isinstance(info.get("duration"), int | float):
        ms = info["duration"] * 1000
    ms = int(ms) if isinstance(ms, int | float) and 0 < ms < MAX_MS else None
    release = meta.get("release_name")
    row, _ = NowPlaying.objects.update_or_create(
        user=user,
        defaults={
            "artist": artist[:500],
            "track": track[:500],
            "release": release[:500] if isinstance(release, str) else "",
            "track_ms": ms,
            "client": (info.get("submission_client") or client or "")[:80],
            "started_at": timezone.now(),
        },
    )
    return row


def current(user):
    """Return the live NowPlaying row for a user, or None once it is over."""
    row = NowPlaying.objects.filter(user=user).first()
    if row is None:
        return None
    length = timedelta(milliseconds=row.track_ms) if row.track_ms else UNKNOWN_LENGTH
    if timezone.now() > row.started_at + length + GRACE:
        return None
    return row


def progress(row):
    """Return (elapsed_seconds, length_seconds or None, percent or None)."""
    elapsed = max(0, int((timezone.now() - row.started_at).total_seconds()))
    if not row.track_ms:
        return elapsed, None, None
    length = row.track_ms // 1000
    return min(elapsed, length), length, min(100, round(100 * elapsed / length))
