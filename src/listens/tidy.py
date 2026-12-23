"""Repair listens recorded before credits were matched: doubles and joined names."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from catalog.normalize import fold_text
from listens import entities
from listens.ingest import WINDOW_SECONDS, _merge
from listens.models import Listen, ListenSource, Track


def doubles(user):
    """Return [(keep, drop)] of one play stored twice by two sources."""
    window = timedelta(seconds=WINDOW_SECONDS)
    pairs, gone, recent = [], set(), []
    rows = (
        Listen.objects.filter(user=user, deleted_at=None)
        .prefetch_related("sources")
        .order_by("listened_at", "pk")
    )
    for row in rows.iterator(chunk_size=2000):
        recent = [r for r in recent if row.listened_at - r.listened_at <= window]
        mine = {s.source for s in row.sources.all()}
        for other in recent:
            if (
                other.pk in gone
                or mine & {s.source for s in other.sources.all()}
                or fold_text(other.track) != fold_text(row.track)
                or not entities.artist_keys(other.artist)
                & entities.artist_keys(row.artist)
            ):
                continue
            pairs.append((other, row))
            gone.add(row.pk)
            break
        recent.append(row)
    return pairs


@transaction.atomic
def merge(keep, drop):
    """Move drop's sources and measurements to keep, then soft-delete drop."""
    _merge(
        keep,
        {
            "release": drop.release,
            "mbid": drop.recording_mbid,
            "track_ms": drop.track_ms,
            "played_ms": drop.played_ms,
            "client": drop.client,
        },
    )
    keep.save()
    ListenSource.objects.filter(listen=drop).update(listen=keep)
    drop.deleted_at = timezone.now()
    drop.save(update_fields=["deleted_at"])


def joined_credits(user):
    """Return [(track, [names])] of songs filed under one joined artist."""
    out = []
    for track in Track.objects.filter(user=user, artist_text__contains=","):
        names = entities.credit_artists(user, track.artist_text)
        if len(names) > 1 and track.artists.count() < len(names):
            out.append((track, names))
    return out


@transaction.atomic
def split_credit(track, names):
    """File a song under each of its artists."""
    track.artists.set([entities.artist_for(track.user, n) for n in names])
