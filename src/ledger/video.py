"""Online videos as Works: YouTube ids, oEmbed titles, channels as containers."""

import re
from urllib.parse import parse_qs, urlparse

import requests

from catalog.models import ExternalId, Kind, Work
from ledger.models import Progress
from relations.models import Relation

OEMBED = "https://www.youtube.com/oembed"
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TIMEOUT = 8


class VideoError(Exception):
    """The link is not a usable video link."""


def video_id(url):
    """Return the 11 character id from a YouTube link, or raise VideoError."""
    parts = urlparse(url.strip())
    if parts.scheme not in ("http", "https") or parts.hostname not in HOSTS:
        msg = "Only YouTube links are supported"
        raise VideoError(msg)
    if parts.hostname == "youtu.be":
        found = parts.path.lstrip("/")
    elif parts.path.startswith(("/shorts/", "/embed/", "/live/")):
        found = parts.path.split("/")[2] if parts.path.count("/") > 1 else ""
    else:
        found = (parse_qs(parts.query).get("v") or [""])[0]
    if not VIDEO_ID.match(found):
        msg = "No video id in that link"
        raise VideoError(msg)
    return found


def oembed(vid):
    """Fetch title and channel for a video id (fixed host, so no SSRF)."""
    watch = f"https://www.youtube.com/watch?v={vid}"
    resp = requests.get(
        OEMBED, params={"url": watch, "format": "json"}, timeout=TIMEOUT
    )
    resp.raise_for_status()
    return resp.json()


def _channel(info):
    name = info.get("author_name", "").strip()
    link = info.get("author_url", "")
    if not name:
        return None
    ref = urlparse(link).path.strip("/") or name
    found = ExternalId.objects.filter(namespace="youtube_channel", value=ref).first()
    if found:
        return found.work
    work = Work.objects.create(kind=Kind.VIDEO, title=name, facets=["channel"])
    ExternalId.objects.create(work=work, namespace="youtube_channel", value=ref)
    return work


def add_video(user, url, fetch=oembed):
    """Add (or find) the video, link it to its channel, plan it. Idempotent."""
    vid = video_id(url)
    found = ExternalId.objects.filter(namespace="youtube", value=vid).first()
    if found:
        work = found.work
    else:
        info = fetch(vid)
        work = Work.objects.create(
            kind=Kind.VIDEO,
            title=info.get("title") or vid,
            image=info.get("thumbnail_url", ""),
            facets=["online"],
        )
        ExternalId.objects.create(work=work, namespace="youtube", value=vid)
        channel = _channel(info)
        if channel:
            Relation.objects.get_or_create(
                from_work=channel,
                to_work=work,
                type=Relation.Type.CONTAINS,
                defaults={"source": "youtube"},
            )
    Progress.objects.get_or_create(
        user=user, work=work, mode="default", defaults={"status": "Planning"}
    )
    return work
