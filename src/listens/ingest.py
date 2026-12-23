"""Record listens and merge the same listen seen by several sources."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q

from catalog.normalize import fold_text
from listens import entities, outbox
from listens.models import Listen, ListenSource

WINDOW_SECONDS = 5


def name_key(artist, track):
    """Return a key that matches the same song across sources."""
    return f"{fold_text(artist)}|{fold_text(track)}"[:300]


@transaction.atomic
def record(user, source, source_ref, listened_at, artist, track, **extra):
    """Store one listen and return (listen, created).

    The same (source, source_ref) is never stored twice. A listen with the same
    song within WINDOW_SECONDS that another source reported is the same listen
    (sources write credits differently, so one shared artist is enough):
    the new source is attached to it instead of making a copy. Two plays seconds
    apart from one source stay two listens, except an exact same-second repeat.
    Optional: release, mbid, track_ms, played_ms, client, raw.
    """
    seen = ListenSource.objects.filter(source=source, source_ref=source_ref).first()
    if seen:
        return seen.listen, False
    mbid = extra.get("mbid", "")
    key = name_key(artist, track)
    same_song = Q(name_key=key) | (Q(recording_mbid=mbid) if mbid else Q(pk=None))
    window = timedelta(seconds=WINDOW_SECONDS)
    around = Listen.objects.filter(
        same_song,
        user=user,
        listened_at__range=(listened_at - window, listened_at + window),
    )
    # a play you deleted stays deleted, whichever source reports it next
    gone = around.exclude(deleted_at=None).first()
    if gone:
        ListenSource.objects.create(listen=gone, source=source, source_ref=source_ref)
        return gone, False
    near = around.filter(deleted_at=None)
    own = near.filter(sources__source=source)
    match = (
        near.exclude(pk__in=own.values("pk")).first()
        or own.filter(listened_at=listened_at).first()
        or _other_credit(user, source, listened_at, window, artist, track)
    )
    created = match is None
    if created:
        match = Listen(
            user=user,
            listened_at=listened_at,
            artist=artist,
            track=track,
            name_key=key,
        )
    _merge(match, extra)
    if match.song_id is None:
        entities.attach(match)
    match.save()
    ListenSource.objects.create(listen=match, source=source, source_ref=source_ref)
    if created:
        outbox.queue(match, source)
    return match, created


def _other_credit(user, source, listened_at, window, artist, track):
    """Return another source's listen of this title by one of the same artists."""
    title = fold_text(track)
    if not title:
        return None
    mine = entities.artist_keys(artist)
    rows = Listen.objects.filter(
        user=user,
        deleted_at=None,
        listened_at__range=(listened_at - window, listened_at + window),
        name_key__endswith=f"|{title}",
    ).exclude(sources__source=source)
    return next((r for r in rows if mine & entities.artist_keys(r.artist)), None)


def _merge(listen, extra):
    """Fill gaps and keep the largest measured played time."""
    listen.release = listen.release or extra.get("release", "")
    listen.recording_mbid = listen.recording_mbid or extra.get("mbid", "")
    listen.track_ms = listen.track_ms or extra.get("track_ms")
    listen.client = listen.client or extra.get("client", "")
    played = extra.get("played_ms")
    if played is not None:
        listen.played_ms = max(listen.played_ms or 0, played)
    if extra.get("raw") and not listen.raw:
        listen.raw = extra["raw"]
