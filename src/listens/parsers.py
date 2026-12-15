"""Turn each source's record into arguments for ingest.record().

Every parser returns a dict with listened_at, artist, track, source_ref and any
of release, mbid, track_ms, played_ms, client, raw; or None when the record is
not a listen (now playing, too short, missing names). A record that is not even
the right shape raises ValueError, never anything else.
"""

import functools
from datetime import UTC, datetime, timedelta

from listens.ingest import name_key

MIN_SPOTIFY_MS = 30_000  # Spotify and Last.fm both only count 30 seconds or more
MAX_MS = 24 * 3_600_000  # no single track is longer than a day
BAD_SHAPE = (
    KeyError,
    TypeError,
    AttributeError,
    ArithmeticError,
    OSError,
    ValueError,
)


def _text(value, limit=None):
    """Return value as clean text: strings only, no NUL bytes, optionally cut."""
    if not isinstance(value, str):
        return ""
    value = value.replace("\x00", "")
    return value[:limit] if limit else value


def _ms(value):
    """Return a sane millisecond count, or None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value) if 0 <= value <= MAX_MS else None


def _guarded(parse):
    """Turn any malformed-record error into ValueError."""

    @functools.wraps(parse)
    def wrapper(record):
        try:
            return parse(record)
        except BAD_SHAPE as e:
            msg = f"Malformed record: {type(e).__name__}"
            raise ValueError(msg) from e

    return wrapper


def _when(stamp):
    """Return a UTC datetime from unix seconds, or None when not a real time."""
    if isinstance(stamp, bool) or not isinstance(stamp, int | float | str):
        return None
    return datetime.fromtimestamp(float(stamp), UTC)


@_guarded
def listenbrainz(item):
    """Parse one ListenBrainz listen, as submitted or as exported."""
    meta = item.get("track_metadata") or {}
    info = meta.get("additional_info") or {}
    artist = _text(meta.get("artist_name"))
    track = _text(meta.get("track_name"))
    when = (
        _when(item.get("listened_at"))
        if not isinstance(item.get("listened_at"), str)
        else None
    )
    if not artist or not track or when is None:
        return None
    mapping = meta.get("mbid_mapping") or {}
    duration = _ms(info.get("duration_ms"))
    if duration is None and isinstance(info.get("duration"), int | float):
        duration = _ms(info["duration"] * 1000)
    return {
        "listened_at": when,
        "artist": artist,
        "track": track,
        "release": _text(meta.get("release_name")),
        "mbid": _text(info.get("recording_mbid") or mapping.get("recording_mbid"), 36),
        "track_ms": duration,
        "client": _text(info.get("submission_client"), 80),
        "source_ref": f"{int(when.timestamp())}:{name_key(artist, track)}"[:200],
        "raw": item,
    }


@_guarded
def spotify(item):
    """Parse one record of Spotify's extended streaming history.

    ts is when the stream ended, so the listen starts ms_played earlier.
    """
    track = _text(item.get("master_metadata_track_name"))
    artist = _text(item.get("master_metadata_album_artist_name"))
    played = _ms(item.get("ms_played")) or 0
    if not track or not artist or played < MIN_SPOTIFY_MS:
        return None
    ended = datetime.fromisoformat(item["ts"])
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=UTC)
    return {
        "listened_at": ended - timedelta(milliseconds=played),
        "artist": artist,
        "track": track,
        "release": _text(item.get("master_metadata_album_album_name")),
        "played_ms": played,
        "source_ref": f"{_text(item.get('spotify_track_uri'))}:{item['ts']}"[:200],
    }


@_guarded
def lastfm(track):
    """Parse one entry of user.getRecentTracks, skipping the now playing one."""
    if (track.get("@attr") or {}).get("nowplaying") == "true":
        return None
    who = track.get("artist") or {}
    artist = _text(who.get("#text") or who.get("name"))
    name = _text(track.get("name"))
    stamp = (track.get("date") or {}).get("uts")
    when = _when(stamp)
    if not artist or not name or when is None:
        return None
    return {
        "listened_at": when,
        "artist": artist,
        "track": name,
        "release": _text((track.get("album") or {}).get("#text")),
        "mbid": _text(track.get("mbid"), 36),
        "source_ref": f"{int(when.timestamp())}:{name_key(artist, name)}"[:200],
    }


@_guarded
def ytmusic(item):
    """Parse one YouTube Music record from a Google Takeout watch history."""
    title = _text(item.get("title"))
    if not title.startswith("Watched "):
        return None
    track = title.removeprefix("Watched ").strip()
    people = item.get("subtitles") or []
    artist = _text(people[0].get("name")) if people else ""
    artist = artist.removesuffix(" - Topic").strip()
    stamp = _text(item.get("time"))
    if not track or not artist or not stamp:
        return None
    when = datetime.fromisoformat(stamp)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    link = _text(item.get("titleUrl"))
    return {
        "listened_at": when,
        "artist": artist,
        "track": track,
        "client": "YouTube Music",
        "source_ref": f"{link}:{stamp}"[:200],
    }


def _first(row, names):
    """Return the first non-empty text among the named columns."""
    for name in names:
        value = _text(row.get(name)).strip()
        if value:
            return value
    return ""


@_guarded
def table(row):
    """Parse one CSV row with artist, track, optional album and a time column."""
    artist = _first(row, ("artist", "artist_name", "artists"))
    track = _first(row, ("track", "track_name", "title", "song"))
    stamp = _first(row, ("time", "timestamp", "listened_at", "date", "played_at"))
    if not artist or not track or not stamp:
        return None
    if stamp.replace(".", "", 1).isdigit():
        when = _when(float(stamp))
    else:
        when = datetime.fromisoformat(stamp)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
    if when is None:
        return None
    return {
        "listened_at": when,
        "artist": artist,
        "track": track,
        "release": _first(row, ("album", "release", "release_name", "album_name")),
        "client": "csv",
        "source_ref": f"{int(when.timestamp())}:{name_key(artist, track)}"[:200],
    }
