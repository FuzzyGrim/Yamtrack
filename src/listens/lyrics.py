"""Lyrics from Navidrome and the 9:16 lyric share card."""

import re

import requests

from listens import covers, share
from listens.models import Note, Take

MAX_PICK = 4
# Both caps keep the densest card (CJK) inside one 9:16 page.
MAX_LINE = 200
MAX_COMMENT = 400
LRC_TAG = re.compile(r"^(\s*\[[^\]]*\])+")


class UnreachableError(Exception):
    """Navidrome did not answer usefully."""


def _call(path, **params):
    """Return the subsonic-response body; {} when the server refuses the call."""
    try:
        reply = covers.subsonic(path, **params)
        if reply.status_code == requests.codes.not_found:  # endpoint unknown
            return {}
        reply.raise_for_status()
        body = reply.json()["subsonic-response"]
        return body if body.get("status", "ok") == "ok" else {}
    except (requests.RequestException, ValueError, KeyError, AttributeError):
        # "from None": the request URL carries the password.
        raise UnreachableError from None


def _song_id(track, names):
    """Find the Navidrome song with this title by one of these artists."""
    found = _call("search3", query=track.title, songCount=20).get("searchResult3")
    title = track.title.casefold()
    for song in (found or {}).get("song") or []:
        who = (song.get("artist") or "").casefold()
        if (song.get("title") or "").casefold() == title and (
            not names or any(n in who or (who and who in n) for n in names)
        ):
            return song.get("id")
    return None


def _clean(values):
    """Return non-empty lyric lines without LRC time tags."""
    out = (LRC_TAG.sub("", str(v)).strip()[:MAX_LINE] for v in values)
    return [v for v in out if v]


def fetch(track):
    """Return the song's lyric lines, [] when there are none."""
    artists = [a.name for a in track.artists.all()] or [track.artist_text]
    names = [n.casefold() for n in artists if n]
    song_id = _song_id(track, names)
    if song_id:
        found = _call("getLyricsBySongId", id=song_id).get("lyricsList") or {}
        sets = found.get("structuredLyrics") or []
        # Synced first: it is the one split into sung lines.
        for entry in sorted(sets, key=lambda s: not s.get("synced")):
            lines = _clean(row.get("value", "") for row in entry.get("line") or [])
            if lines:
                return lines
    plain = _call("getLyrics", artist=artists[0] or "", title=track.title)
    return _clean(str((plain.get("lyrics") or {}).get("value") or "").splitlines())


def commentary(user, track):
    """Return your words on the song: the take, else the newest note."""
    take = Take.objects.filter(user=user, track=track).exclude(text="").first()
    note = Note.objects.filter(user=user, track=track).exclude(text="")
    found = take or note.order_by("-created_at").first()
    return found.text if found else ""


def card(track, lines, comment=""):
    """Return (media, cover) for the picked lines, ready for the renderer."""
    # "||" means a spoiler to the renderer; in a lyric it is only punctuation.
    text = "\n".join(line.replace("||", "| |") for line in lines)
    if comment:
        comment = " ".join(share.share_card._plain(comment).split())
        if len(comment) > MAX_COMMENT:
            comment = comment[: MAX_COMMENT - 1].rstrip() + chr(0x2026)
            if comment.count("||") % 2:  # never cut a spoiler open
                comment = comment[:-1] + "||"
        text += "\n\n" + comment
    media = share._media(track.title, [track.artist_text], text, None, None)
    media.verbatim = True  # lyrics are not Markdown
    return media, share.release_cover(track.release)
