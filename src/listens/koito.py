"""Read a Koito or Navidrome database (SQLite) as listen records.

Navidrome keeps its own play history in a scrobbles table; reading it fills the gap
when a ListenBrainz link to another server was down. Same song within seconds of a
listen from another source merges, so importing a whole file is safe.

Koito keeps one row per listen (track, unix second, client) and the names in
alias tables. The reader is read-only and returns plain dicts for ingest.
"""

import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from listens.parsers import MAX_MS, _text

SQLITE_MAGIC = b"SQLite format 3\x00"

QUERY = """
SELECT l.listened_at, l.client, t.id, t.musicbrainz_id, t.duration,
  (SELECT alias FROM track_aliases a WHERE a.track_id = t.id
     ORDER BY is_primary DESC, rowid LIMIT 1),
  (SELECT alias FROM release_aliases r WHERE r.release_id = t.release_id
     ORDER BY is_primary DESC, rowid LIMIT 1),
  (SELECT group_concat(name, ', ') FROM (
     SELECT (SELECT alias FROM artist_aliases x WHERE x.artist_id = at.artist_id
               ORDER BY is_primary DESC, rowid LIMIT 1) AS name
     FROM artist_tracks at WHERE at.track_id = t.id
     ORDER BY at.is_primary DESC, at.artist_id))
FROM listens l JOIN tracks t ON t.id = l.track_id
ORDER BY l.listened_at
"""

NAVIDROME_QUERY = """
SELECT s.submission_time, m.id, m.mbz_recording_id, m.duration, m.title,
  m.album, m.artist, {owner}
FROM scrobbles s JOIN media_file m ON m.id = s.media_file_id {join}
ORDER BY s.submission_time
"""
NAVIDROME_OWNER = ("u.user_name", "LEFT JOIN user u ON u.id = s.user_id")


def _navidrome_row(row):
    """Turn one Navidrome scrobble row into ingest arguments, or None."""
    stamp, media_id, mbid, seconds, track, release, artist, owner = row
    parsed = _row(
        (stamp, "navidrome", media_id, mbid, int(seconds or 0), track, release, artist)
    )
    if parsed is not None:
        parsed["source"] = "navidrome"
        parsed["source_ref"] = f"{media_id}:{stamp}"
        parsed["owner"] = owner or ""
    return parsed


def _row(row):
    """Turn one query row into ingest arguments, or None when unusable."""
    stamp, client, track_id, mbid, seconds, track, release, artist = row
    track, artist = _text(track), _text(artist)
    if not track or not artist or not isinstance(stamp, int) or stamp <= 0:
        return None
    ms = (
        seconds * 1000
        if isinstance(seconds, int) and 0 < seconds * 1000 <= MAX_MS
        else None
    )
    return {
        "listened_at": datetime.fromtimestamp(stamp, UTC),
        "artist": artist,
        "track": track,
        "release": _text(release),
        "mbid": _text(mbid, 36),
        "track_ms": ms,
        "client": _text(client, 80),
        "source_ref": f"{track_id}:{stamp}",
    }


def _navidrome_query(connection):
    """Ask for each play's Navidrome account where the database can tell."""
    tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master")}
    columns = {r[1] for r in connection.execute("PRAGMA table_info(scrobbles)")}
    known = "user" in tables and "user_id" in columns
    owner, join = NAVIDROME_OWNER if known else ("''", "")
    return NAVIDROME_QUERY.format(owner=owner, join=join)


def rows(connection):
    """Yield one record per usable listen from an open Koito database."""
    connection.execute("PRAGMA query_only = ON")
    try:
        navidrome = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'scrobbles'"
        ).fetchone()
        cursor = connection.execute(
            _navidrome_query(connection) if navidrome else QUERY
        )
    except sqlite3.DatabaseError as e:
        msg = f"Not a Koito or Navidrome database: {e}"
        raise ValueError(msg) from e
    for row in cursor:
        parsed = (_navidrome_row if navidrome else _row)(row)
        if parsed is not None:
            yield parsed


def read_bytes(data):
    """Return the records of a Koito database held in memory."""
    connection = sqlite3.connect(":memory:")
    try:
        connection.deserialize(data)
        return list(rows(connection))
    except sqlite3.DatabaseError as e:
        msg = f"Not a Koito database: {e}"
        raise ValueError(msg) from e
    finally:
        connection.close()


def read_path(path):
    """Return the records of a Koito database file, including its -wal and -shm.

    The files are copied first so a running Koito is never touched.
    """
    path = Path(path)
    with tempfile.TemporaryDirectory() as tmp:
        for suffix in ("", "-wal", "-shm"):
            part = Path(str(path) + suffix)
            if part.is_file():
                shutil.copy(part, Path(tmp) / ("koito.db" + suffix))
        connection = sqlite3.connect(Path(tmp) / "koito.db")
        try:
            return list(rows(connection))
        except sqlite3.DatabaseError as e:
            msg = f"Not a Koito database: {e}"
            raise ValueError(msg) from e
        finally:
            connection.close()
