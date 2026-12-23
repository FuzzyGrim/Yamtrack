"""Edit the music catalogue: names, aliases, merges, credits and deletion.

A row's key never changes, so later scrobbles keep landing on it after a rename.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from catalog.normalize import fold_text
from listens import entities, outbox
from listens.models import Artist, Listen, ListenSource, NowPlaying, Release, Track

MAX_NAME = 500
MAX_ALIASES = 100
WEB_SOURCE = "koito-web"


class EditError(ValueError):
    """An edit that cannot be done as asked."""


def shown_field(row):
    """Return the model field holding the shown name."""
    return "name" if isinstance(row, Artist) else "title"


def _alias_key(row, name):
    """Return the key a scrobble using this name would carry."""
    if isinstance(row, Artist):
        return fold_text(name)[:300]
    head, _, tail = row.key.partition("|")
    if isinstance(row, Release):
        return f"{fold_text(name)}|{tail}"[:300]
    return f"{head}|{fold_text(name)}"[:300]


def add_alias(row, name):
    """Add another name for a row; later scrobbles under it land here too."""
    name = name.strip()
    if not name or len(name) > MAX_NAME:
        msg = f"alias must be 1 to {MAX_NAME} characters"
        raise EditError(msg)
    if name == getattr(row, shown_field(row)) or name in row.aliases:
        return
    if len(row.aliases) >= MAX_ALIASES:
        msg = "too many aliases"
        raise EditError(msg)
    row.aliases = [*row.aliases, name]
    key = _alias_key(row, name)
    if key != row.key and key not in row.extra_keys:
        row.extra_keys = [*row.extra_keys, key]
    row.save(update_fields=["aliases", "extra_keys"])


def delete_alias(row, name):
    """Remove a name. The shown name cannot be removed."""
    if name == getattr(row, shown_field(row)):
        msg = "the primary alias cannot be deleted"
        raise EditError(msg)
    if name not in row.aliases:
        msg = "alias not found"
        raise EditError(msg)
    row.aliases = [a for a in row.aliases if a != name]
    key = _alias_key(row, name)
    row.extra_keys = [k for k in row.extra_keys if k != key]
    row.save(update_fields=["aliases", "extra_keys"])


def set_primary(row, name):
    """Show one of the row's aliases as its name; the old name becomes an alias."""
    field = shown_field(row)
    old = getattr(row, field)
    if name == old:
        return
    if name not in row.aliases:
        msg = "alias not found"
        raise EditError(msg)
    row.aliases = [old, *(a for a in row.aliases if a != name)]
    setattr(row, field, name)
    row.save(update_fields=[field, "aliases"])


@transaction.atomic
def merge(source, target):
    """Fold one album or song (or artist) into another of the same kind."""
    if source.pk == target.pk:
        msg = "cannot merge a thing into itself"
        raise EditError(msg)
    if isinstance(target, Artist):
        entities.merge_artists(source, target)
        return
    if isinstance(target, Release):
        source.tracks.update(release=target)
        target.artists.add(*source.artists.all())
        entities.move_take(source, target, "release")
    else:
        Listen.objects.filter(song=source).update(song=target)
        source.notes.update(track=target)
        entities.move_take(source, target, "track")
        if target.release_id is None and source.release_id:
            target.release = source.release
            target.save(update_fields=["release"])
    entities.merge_names(source, target)
    source.delete()


def _drop_tracks(tracks):
    """Delete songs; their listens are kept but marked deleted."""
    Listen.objects.filter(song__in=tracks, deleted_at=None).update(
        deleted_at=timezone.now()
    )
    Track.objects.filter(pk__in=[t.pk for t in tracks]).delete()


@transaction.atomic
def delete(row):
    """Delete an artist, album or song with its listens, as Koito does."""
    if isinstance(row, Track):
        _drop_tracks([row])
        return
    if isinstance(row, Release):
        _drop_tracks(list(row.tracks.all()))
    else:
        # Only what is credited to this artist alone goes with them.
        _drop_tracks([t for t in row.tracks.all() if t.artists.count() == 1])
        for release in list(row.releases.all()):
            if release.artists.count() == 1:
                release.delete()
    row.delete()


def add_listen(track, when, client):
    """Record a listen of a known song at a time, once."""
    ref = f"{track.pk}:{int(when.timestamp())}"
    seen = ListenSource.objects.filter(source=WEB_SOURCE, source_ref=ref).first()
    if seen:
        Listen.objects.filter(pk=seen.listen_id).update(deleted_at=None)
        return
    with transaction.atomic():
        listen = Listen.objects.create(
            user=track.user,
            listened_at=when,
            artist=track.artist_text,
            track=track.title,
            release=track.release.title if track.release else "",
            name_key=track.key,
            track_ms=track.duration_ms,
            client=client[:80],
            song=track,
        )
        ListenSource.objects.create(listen=listen, source=WEB_SOURCE, source_ref=ref)
        outbox.queue(listen, WEB_SOURCE)


def delete_listen(user, track_id, when):
    """Mark deleted the listens of one song within the given second."""
    Listen.objects.filter(
        user=user,
        song_id=track_id,
        deleted_at=None,
        listened_at__gte=when,
        listened_at__lt=when + timedelta(seconds=1),
    ).update(deleted_at=timezone.now())


@transaction.atomic
def purge(user):
    """Remove all of one user's music data. Nothing else in the library is touched."""
    for model in (Listen, Track, Release, Artist, NowPlaying):
        model.objects.filter(user=user).delete()
