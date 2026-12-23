"""Share cards for music commentary: adapt a take or a note to the card renderer."""

from io import BytesIO
from types import SimpleNamespace

import requests
from PIL import Image, UnidentifiedImageError

from app import share_card
from listens import covers
from listens.models import Listen, Release
from listens.reactions import REACTIONS


def release_cover(release):
    """Return the album cover as an image, from its stored URL or Navidrome."""
    if release is None:
        return None
    covers.borrow(release)
    if release.cover_url:
        return share_card._fetch_cover(release.cover_url)
    try:
        found = covers.navidrome_image(release)
        return Image.open(BytesIO(found[0])).convert("RGB") if found else None
    except (requests.RequestException, ValueError, UnidentifiedImageError):
        return None


def plays(user, take):
    """Count live listens of a take's artist, album or song."""
    where = {
        "artist_id": {"song__artists": take.artist_id},
        "release_id": {"song__release": take.release_id},
        "track_id": {"song": take.track_id},
    }
    for field, lookup in where.items():
        if getattr(take, field):
            return Listen.objects.filter(user=user, deleted_at=None, **lookup).count()
    return 0


def _plays_text(count):
    return f"{count} play{'' if count == 1 else 's'}"


def _media(title, meta, notes, score, when, facts=()):
    """Return an object shaped like a tracked item, which the renderer reads."""
    item = SimpleNamespace(
        title=title,
        image="",
        release_year=None,
        media_type="music",
        season_number=None,
        episode_number=None,
        meta=[m for m in meta if m],
    )
    return SimpleNamespace(
        item=item,
        notes=notes,
        score=score,
        status="",
        end_date=when,
        start_date=None,
        card_facts=list(facts),
    )


def take_card(take):
    """Return (media, cover) for one take on an artist, album or song."""
    subject = take.subject
    if take.artist_id:
        title, extra = take.artist.name, ""
        cover = (
            Release.objects.filter(artists=take.artist_id)
            .order_by("-cover_url", "pk")
            .first()
        )
    elif take.release_id:
        title, extra, cover = take.release.title, "", take.release
    else:
        title, extra = take.track.title, take.track.artist_text
        cover = take.track.release
    meta = [take.kind.title(), extra, "Loved" if take.loved else ""]
    media = _media(
        title or str(subject),
        meta,
        take.text,
        take.rating,
        take.updated_at,
        [_plays_text(plays(take.user, take))],
    )
    return media, release_cover(cover)


def note_card(note):
    """Return (media, cover) for one reaction or note on a song."""
    track = note.track
    meta = ["Song comment", track.artist_text, dict(REACTIONS).get(note.reaction, "")]
    count = Listen.objects.filter(user=note.user, deleted_at=None, song=track).count()
    media = _media(
        track.title, meta, note.text, None, note.created_at, [_plays_text(count)]
    )
    return media, release_cover(track.release)
