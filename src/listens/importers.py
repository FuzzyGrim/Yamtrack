"""Import listening history from files and from Last.fm."""

import csv
import io
import json
import zipfile

import requests

from listens import koito, parsers
from listens.ingest import record

MAX_MEMBER_BYTES = 200 * 1024 * 1024


def _loads(text):
    """Parse JSON; a hostile nesting depth is a ValueError, not a crash."""
    try:
        return json.loads(text)
    except RecursionError as e:
        msg = "JSON nested too deeply"
        raise ValueError(msg) from e


def _records(data):
    """Return dict records from JSON, JSON lines, or a Last.fm API page."""
    text = data.decode("utf-8-sig")
    try:
        loaded = _loads(text)
    except ValueError:
        loaded = [_loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(loaded, dict):
        recent = loaded.get("recenttracks")
        tracks = recent.get("track") if isinstance(recent, dict) else None
        loaded = tracks or [loaded]
    if isinstance(loaded, dict):  # Last.fm sends one track as an object
        loaded = [loaded]
    if not isinstance(loaded, list):
        msg = "Expected a list of listens"
        raise ValueError(msg)  # noqa: TRY004
    return loaded


# Adapters: (key, label, what to upload). The Connections page lists these.
ADAPTERS = [
    ("listenbrainz", "ListenBrainz", "Export from listenbrainz.org (.json or .zip)"),
    ("lastfm", "Last.fm", "Sync with an API key, or a recenttracks JSON page"),
    ("spotify", "Spotify", "Extended streaming history (.json or .zip)"),
    ("ytmusic", "YouTube Music", "Google Takeout, YouTube Music history (.json)"),
    ("koito", "Koito and Navidrome", "A koito.db or Navidrome database file"),
    ("csv", "CSV", "Columns artist, track, album (optional), time (unix or ISO)"),
]


def _csv_records(data):
    """Return one dict per CSV row, lower-cased headers, marked as CSV."""
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    return [
        {"_csv": True, **{(k or "").strip().lower(): v for k, v in row.items()}}
        for row in rows
    ]


def _parser_for(rec):
    if rec.get("header") == "YouTube Music":
        return "ytmusic", parsers.ytmusic
    if "_csv" in rec:
        return "csv", lambda r: parsers.table(
            {k: v for k, v in r.items() if k != "_csv"}
        )
    if "track_metadata" in rec:
        return "listenbrainz", parsers.listenbrainz
    if "ts" in rec:
        return "spotify", parsers.spotify
    if "date" in rec or "@attr" in rec:
        return "lastfm", parsers.lastfm
    msg = "Not a ListenBrainz, Spotify or Last.fm record"
    raise ValueError(msg)


def import_records(user, records):
    """Record every listen in records. Returns counts."""
    counts = {"read": 0, "new": 0, "merged": 0, "skipped": 0}
    for rec in records:
        if not isinstance(rec, dict):
            msg = "Not a ListenBrainz, Spotify or Last.fm record"
            raise ValueError(msg)  # noqa: TRY004
        name, parse = _parser_for(rec)
        counts["read"] += 1
        row = parse(rec)
        if row is None:
            counts["skipped"] += 1
            continue
        _, created = record(user, name, **row)
        counts["new" if created else "merged"] += 1
    return counts


def import_koito(user, records):
    """Record listens read from a Koito or Navidrome database. Returns counts."""
    counts = {"read": 0, "new": 0, "merged": 0, "skipped": 0}
    for row in records:
        counts["read"] += 1
        row.pop("owner", None)
        _, created = record(user, row.pop("source", "koito"), **row)
        counts["new" if created else "merged"] += 1
    return counts


def import_file(user, filename, data):
    """Import one upload: a Koito database, a .json, .jsonl or a .zip of them."""
    if data.startswith(koito.SQLITE_MAGIC):
        return import_koito(user, koito.read_bytes(data))
    parts = [(filename, data)]
    if filename.lower().endswith(".csv"):
        return import_records(user, _csv_records(data))
    if filename.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            parts = [
                (i.filename, z.read(i))
                for i in z.infolist()
                if i.filename.lower().endswith((".json", ".jsonl"))
                and 0 < i.file_size <= MAX_MEMBER_BYTES
            ]
    total = {"read": 0, "new": 0, "merged": 0, "skipped": 0}
    for _, blob in parts:
        for key, value in import_records(user, _records(blob)).items():
            total[key] += value
    return total


def sync_lastfm(user, api_key, lastfm_user, since=None, get=requests.get):
    """Fetch Last.fm scrobbles (all, or after unix time since) and record them."""
    counts = {"read": 0, "new": 0, "merged": 0, "skipped": 0}
    page = 1
    while True:
        params = {
            "method": "user.getrecenttracks",
            "user": lastfm_user,
            "api_key": api_key,
            "format": "json",
            "limit": 200,
            "page": page,
        }
        if since:
            params["from"] = since
        reply = get("https://ws.audioscrobbler.com/2.0/", params=params, timeout=30)
        reply.raise_for_status()
        body = reply.json()
        if "error" in body:
            msg = f"Last.fm error {body['error']}: {body.get('message', '')}"
            raise ValueError(msg)
        recent = body["recenttracks"]
        for key, value in import_records(user, recent.get("track", [])).items():
            counts[key] += value
        if page >= int(recent["@attr"]["totalPages"]):
            return counts
        page += 1
