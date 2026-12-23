"""Artists, albums and songs behind the listen ledger.

Listens keep their text. These rows are what commentary, links and pages attach to.
Songs share Listen.name_key, so every source lands on the same row.
"""

import re

from django.db import transaction
from django.db.models import Q

from catalog.normalize import fold_text
from listens.models import Artist, Listen, Release, Track

# "QARAN • Badshah", "A; B", "A / B", "A feat. B". A bare "&" or comma is a real
# name often ("Earth, Wind & Fire"), so it is never split by rule; use the merge tool.
SPLIT = re.compile(
    r"[•·;]|(?<=\s)/(?=\s)|(?<=\s)(?:feat\.?|ft\.?|featuring)(?=\s)", re.IGNORECASE
)


def split_artists(text):
    """Return the artist names inside one credit string, in order, without repeats."""
    seen, out = set(), []
    for raw in SPLIT.split(text or ""):
        part = raw.strip()
        key = fold_text(part)
        if key and key not in seen:
            seen.add(key)
            out.append(part)
    return out


def credit_artists(user, text):
    """Split a credit, breaking on commas only when every part is a known artist.

    "A, B" is two people once both have been heard alone; "Earth, Wind & Fire"
    stays whole.
    """
    out = []
    for name in split_artists(text) or [text]:
        parts = [p.strip() for p in name.split(",") if p.strip()]
        known = len(parts) > 1 and all(
            find(Artist, user, fold_text(p)[:300]) for p in parts
        )
        out += parts if known else [name]
    return list(dict.fromkeys(out))


def artist_keys(text):
    """Return every name a credit could mean, for telling whether two overlap."""
    names = split_artists(text) or [text]
    return {fold_text(p) for n in names for p in [n, *n.split(",")] if p.strip()}


def find(model, user, key):
    """Return the user's row matching a key, also through aliases and merges."""
    row = model.objects.filter(user=user, key=key).first()
    if row is not None:
        return row
    # ponytail: scans the renamed or merged rows; a key table if there are thousands.
    others = model.objects.filter(user=user).exclude(extra_keys=[])
    return next((other for other in others if key in other.extra_keys), None)


def artist_for(user, name, mbid=""):
    """Return the Artist row for a name, creating it."""
    key = fold_text(name)[:300]
    return (
        find(Artist, user, key)
        or Artist.objects.get_or_create(
            user=user, key=key, defaults={"name": name.strip()[:500], "mbid": mbid}
        )[0]
    )


def release_for(user, title, artists):
    """Return the Release row for a title and its first artist, creating it."""
    first = artists[0].key if artists else ""
    key = f"{fold_text(title)}|{first}"[:300]
    release = find(Release, user, key)
    if release is None:
        release, _ = Release.objects.get_or_create(
            user=user, key=key, defaults={"title": title.strip()[:500]}
        )
    if artists:
        release.artists.add(*artists)
    return release


def attach(listen):
    """Set listen.song (creating artists, album and song as needed). Not saved."""
    user = listen.user
    track = find(Track, user, listen.name_key)
    if track is None:
        names = credit_artists(user, listen.artist)
        artists = [artist_for(user, n) for n in names]
        track = Track.objects.create(
            user=user,
            key=listen.name_key,
            title=listen.track,
            artist_text=listen.artist,
            mbid=listen.recording_mbid,
            duration_ms=listen.track_ms,
        )
        track.artists.set(artists)
    if track.release_id is None and listen.release:
        track.release = release_for(user, listen.release, list(track.artists.all()))
        track.save(update_fields=["release"])
    if not track.duration_ms and listen.track_ms:
        track.duration_ms = listen.track_ms
        track.save(update_fields=["duration_ms"])
    listen.song = track
    return track


def backfill(user=None):
    """Give every listen without a song row its song. Returns counts. Safe to repeat."""
    todo = Listen.objects.filter(song=None, deleted_at=None)
    if user is not None:
        todo = todo.filter(user=user)
    songs = 0
    pairs = todo.order_by().values_list("user_id", "name_key").distinct()
    for user_id, key in list(pairs):
        sample = todo.filter(user_id=user_id, name_key=key).exclude(release="").first()
        sample = sample or todo.filter(user_id=user_id, name_key=key).first()
        if sample is None:
            continue
        track = attach(sample)
        Listen.objects.filter(user_id=user_id, name_key=key, song=None).update(
            song=track
        )
        songs += 1
    return {
        "songs": songs,
        "artists": Artist.objects.count(),
        "albums": Release.objects.count(),
        "left": Listen.objects.filter(song=None, deleted_at=None).count(),
    }


def merge_names(source, target):
    """Make target answer to every name and key source had."""
    shown = "name" if isinstance(source, Artist) else "title"
    names = [*target.aliases, getattr(source, shown), *source.aliases]
    target.aliases = [n for n in dict.fromkeys(names) if n != getattr(target, shown)]
    keys = [*target.extra_keys, source.key, *source.extra_keys]
    target.extra_keys = list(dict.fromkeys(keys))
    target.save(update_fields=["aliases", "extra_keys"])


def move_take(source, target, field):
    """Give target the commentary of source unless it has its own."""
    take = source.takes.first()
    if take and not target.takes.exists():
        setattr(take, field, target)
        take.save(update_fields=[field])


@transaction.atomic
def merge_artists(source, target):
    """Fold source into target: songs, albums and commentary move; source goes."""
    if source.pk == target.pk or source.user_id != target.user_id:
        return False
    for track in source.tracks.all():
        track.artists.add(target)
        track.artists.remove(source)
    for release in source.releases.all():
        release.artists.add(target)
        release.artists.remove(source)
        # A new song of this album now resolves to the target artist's key.
        title = release.key.rsplit("|", 1)[0]
        release.extra_keys = [*release.extra_keys, f"{title}|{target.key}"[:300]]
        release.save(update_fields=["extra_keys"])
    for model in (Track, Release):
        model.objects.filter(primary_artist=source).update(primary_artist=target)
    move_take(source, target, "artist")
    merge_names(source, target)
    source.delete()
    return True


def search(user, q, limit=8):
    """Return (artists, albums, songs) whose names contain q."""
    q = q.strip()
    if not q:
        return [], [], []
    return (
        list(Artist.objects.filter(user=user, name__icontains=q)[:limit]),
        list(Release.objects.filter(user=user, title__icontains=q)[:limit]),
        list(
            Track.objects.filter(
                Q(title__icontains=q) | Q(artist_text__icontains=q), user=user
            )[:limit]
        ),
    )
