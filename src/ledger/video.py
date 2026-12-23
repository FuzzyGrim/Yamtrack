"""Online videos as Works: ids, titles from each site, channels as containers.

YouTube and Vimeo answer oEmbed without a key, Twitch needs the Twitch app that
IGDB already uses, and other sites work only with a yt-dlp you installed.
"""

import json
import re
import shlex
import subprocess
from urllib.parse import parse_qs, urlparse

import requests
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.conf import settings

from app.providers import igdb
from catalog.models import ExternalId, Kind, Work
from ledger.models import Progress
from relations.models import Relation

OEMBED = "https://www.youtube.com/oembed"
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TIMEOUT = 8
FEED = "https://www.youtube.com/feeds/videos.xml"
FEED_ID = re.compile(r"^[A-Za-z0-9_-]{10,64}$")
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"


class VideoError(Exception):
    """The link is not a usable video link."""


VIMEO_OEMBED = "https://vimeo.com/api/oembed.json"
VIMEO_HOSTS = {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}
TWITCH_HOSTS = {"twitch.tv", "www.twitch.tv", "m.twitch.tv", "clips.twitch.tv"}
HELIX = "https://api.twitch.tv/helix"
SLUG = re.compile(r"^[A-Za-z0-9_-]{4,100}$")
# A fixed list, so a link can never make the server fetch an address of its own.
YTDLP_HOSTS = {
    "archive.org",
    "dailymotion.com",
    "www.dailymotion.com",
    "nebula.tv",
    "www.nebula.tv",
    "ted.com",
    "www.ted.com",
}
YTDLP_TIMEOUT = 60


def vimeo(ident):
    """Fetch title and author from Vimeo's oEmbed endpoint."""
    resp = requests.get(
        VIMEO_OEMBED,
        params={"url": f"https://vimeo.com/{ident}"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def twitch(kind, ident):
    """Fetch a video ("videos") or clip ("clips") from the Twitch API."""
    if not (settings.IGDB_ID and settings.IGDB_SECRET):
        msg = "Twitch links need the IGDB client ID and secret (a Twitch app)"
        raise VideoError(msg)
    resp = requests.get(
        f"{HELIX}/{kind}",
        params={"id": ident},
        headers={
            "Authorization": f"Bearer {igdb.get_access_token()}",
            "Client-Id": settings.IGDB_ID,
        },
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    rows = resp.json().get("data") or []
    if not rows:
        msg = "Twitch has no such video"
        raise VideoError(msg)
    row = rows[0]
    name = row.get("user_name") or row.get("broadcaster_name") or ""
    thumb = row.get("thumbnail_url") or ""
    return {
        "title": row.get("title"),
        "author_name": name,
        "author_url": f"https://www.twitch.tv/{name.lower()}" if name else "",
        "thumbnail_url": thumb.replace("%{width}", "320").replace("%{height}", "180"),
    }


def ytdlp(url):
    """Ask the yt-dlp program for a video's title, without downloading it."""
    cmd = [
        *shlex.split(settings.ML_YTDLP_CMD),
        "--dump-single-json",
        "--skip-download",
        "--no-playlist",
        "--",
        url,
    ]
    try:
        done = subprocess.run(  # noqa: S603
            cmd, capture_output=True, text=True, timeout=YTDLP_TIMEOUT, check=True
        )
        data = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        msg = "yt-dlp could not read that link"
        raise VideoError(msg) from e
    return {
        "title": data.get("title"),
        "author_name": data.get("channel") or data.get("uploader") or "",
        "author_url": data.get("channel_url") or data.get("uploader_url") or "",
        "thumbnail_url": data.get("thumbnail") or "",
    }


def _identify(url):
    """Return (namespace, id, fetch) for a link, or raise VideoError."""
    url = url.strip()
    parts = urlparse(url)
    host = parts.hostname
    if parts.scheme in ("http", "https"):
        path = parts.path.strip("/").split("/")
        if host in VIMEO_HOSTS:
            ident = next((p for p in path if p.isdecimal()), "")
            if ident:
                return "vimeo", ident, vimeo
        elif host in TWITCH_HOSTS:
            if host == "clips.twitch.tv" or "clip" in path:
                if SLUG.match(path[-1]):
                    return "twitch_clip", path[-1], lambda i: twitch("clips", i)
            elif path[0] == "videos" and path[-1].isdecimal():
                return "twitch", path[-1], lambda i: twitch("videos", i)
        elif host in HOSTS:
            return "youtube", video_id(url), oembed
        elif host in YTDLP_HOSTS and settings.ML_YTDLP_CMD:
            ident = f"{host.removeprefix('www.')}{parts.path}"[:120]
            return "ytdlp", ident, lambda _: ytdlp(url)
    msg = "Use a YouTube, Vimeo or Twitch video link"
    raise VideoError(msg)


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


def _channel(info, namespace):
    name = str(info.get("author_name") or "").strip()
    link = info.get("author_url") or ""
    if not name:
        return None
    ref = (urlparse(link).path.strip("/") or name)[:120]
    found = ExternalId.objects.filter(namespace=namespace, value=ref).first()
    if found:
        return found.work
    work = Work.objects.create(kind=Kind.VIDEO, title=name, facets=["channel"])
    ExternalId.objects.create(work=work, namespace=namespace, value=ref)
    return work


def _work(vid, fetch, site="youtube"):
    """Find the video, or create it and link it to its channel."""
    found = ExternalId.objects.filter(namespace=site, value=vid).first()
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
        ExternalId.objects.create(work=work, namespace=site, value=vid)
        channel = _channel(info, f"{site.split('_')[0]}_channel")
        if channel:
            Relation.objects.get_or_create(
                from_work=channel,
                to_work=work,
                type=Relation.Type.CONTAINS,
                defaults={"source": site},
            )
    return work


def work_from_history(vid, row):
    """Make the video from a Takeout row, without asking YouTube."""
    channel = (row.get("subtitles") or [{}])[0]
    info = {
        "title": str(row.get("title", "")).removeprefix("Watched ")[:200],
        "author_name": channel.get("name", ""),
        "author_url": channel.get("url", ""),
    }
    return _work(vid, lambda _: info)


def feed_ref(url):
    """Return ("playlist"|"channel", id) for a playlist or channel link, else None."""
    parts = urlparse(url.strip())
    if parts.scheme not in ("http", "https") or parts.hostname not in HOSTS:
        return None
    query = parse_qs(parts.query)
    listed = (query.get("list") or [""])[0]
    if parts.path == "/playlist" and FEED_ID.match(listed):
        return "playlist", listed
    head, _, rest = parts.path.lstrip("/").partition("/")
    if head == "channel" and FEED_ID.match(rest.split("/")[0]):
        return "channel", rest.split("/")[0]
    return None


def feed(kind, ident):
    """Fetch the public Atom feed of a playlist or channel (fixed host, no key)."""
    resp = requests.get(FEED, params={f"{kind}_id": ident}, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.content


def add_feed(user, url, fetch=feed):
    """Add a playlist or channel with its latest videos (the feed holds up to 15).

    Adding the same link again picks up new videos. Returns the container work.
    """
    ref = feed_ref(url)
    if ref is None:
        msg = "Not a playlist or channel link"
        raise VideoError(msg)
    kind, ident = ref
    try:
        root = ElementTree.fromstring(fetch(kind, ident))
    except (ElementTree.ParseError, DefusedXmlException) as e:
        msg = "YouTube sent no readable feed"
        raise VideoError(msg) from e
    title = root.findtext(f"{ATOM}title") or ident
    author = root.findtext(f"{ATOM}author/{ATOM}name") or ""
    namespace = f"youtube_{kind}"
    found = ExternalId.objects.filter(namespace=namespace, value=ident).first()
    if found:
        container = found.work
    else:
        container = Work.objects.create(kind=Kind.VIDEO, title=title, facets=[kind])
        ExternalId.objects.create(work=container, namespace=namespace, value=ident)
    for entry in root.iter(f"{ATOM}entry"):
        vid = entry.findtext(f"{YT}videoId") or ""
        if not VIDEO_ID.match(vid):
            continue
        info = {
            "title": entry.findtext(f"{ATOM}title"),
            "author_name": entry.findtext(f"{ATOM}author/{ATOM}name") or author,
            "author_url": entry.findtext(f"{ATOM}author/{ATOM}uri") or "",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
        }
        work = _work(vid, lambda _, info=info: info)
        Relation.objects.get_or_create(
            from_work=container,
            to_work=work,
            type=Relation.Type.CONTAINS,
            defaults={"source": "youtube"},
        )
        Progress.objects.get_or_create(
            user=user, work=work, mode="default", defaults={"status": "Planning"}
        )
    return container


def add_video(user, url, fetch=None):
    """Add (or find) the video, link it to its channel, plan it. Idempotent."""
    site, ident, site_fetch = _identify(url)
    work = _work(ident, fetch or site_fetch, site)
    Progress.objects.get_or_create(
        user=user, work=work, mode="default", defaults={"status": "Planning"}
    )
    return work
