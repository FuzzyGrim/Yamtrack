"""Optional local cache of remote cover art, with a size limit (off by default)."""

import hashlib
import logging
import re
from pathlib import Path

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core import signing
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.urls import reverse
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)

# Only these hosts are ever fetched, so the proxy cannot be pointed elsewhere.
HOSTS = (
    "image.tmdb.org",
    "images.igdb.com",
    "cdn.myanimelist.net",
    "s4.anilist.co",
    "covers.openlibrary.org",
    "comicvine.gamespot.com",
    "cf.geekdo-images.com",
    "cdn.mangaupdates.com",
    "assets.hardcover.app",
)
_HOSTS = "|".join(map(re.escape, HOSTS))
IMG = re.compile(rf'(?<=src=")https://(?:{_HOSTS})/[^"\s<>]+(?=")')
MAX_FILE = 5 * 1024 * 1024
TYPES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG": "image/png",
    b"RIFF": "image/webp",
    b"GIF8": "image/gif",
}
SALT = "poster"


def _sniff(data):
    return next((t for magic, t in TYPES.items() if data.startswith(magic)), None)


def _evict(folder, limit):
    """Drop the longest untouched files until the folder fits."""
    files = sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime)
    total = sum(p.stat().st_size for p in files)
    for path in files:
        if total <= limit:
            return
        total -= path.stat().st_size
        path.unlink(missing_ok=True)


def proxied(url):
    """Return the local address that serves this remote image."""
    return reverse("poster", args=[signing.dumps(url, salt=SALT, compress=True)])


class PosterCacheMiddleware:
    """Point cover images in HTML pages at the local cache."""

    def __init__(self, get_response):
        """Keep the next handler."""
        self.get_response = get_response

    def __call__(self, request):
        """Rewrite image addresses when the cache is on."""
        response = self.get_response(request)
        if (
            settings.POSTER_CACHE_MB
            and not response.streaming
            and response.get("Content-Type", "").startswith("text/html")
        ):
            html = response.content.decode(response.charset)
            response.content = IMG.sub(lambda m: proxied(m[0]), html)
            if response.has_header("Content-Length"):
                response["Content-Length"] = len(response.content)
        return response


@login_not_required
@require_safe
def poster(_request, token):
    """Serve one cover from disk, fetching it the first time."""
    try:
        url = signing.loads(token, salt=SALT)
    except signing.BadSignature as error:
        raise Http404 from error
    folder = Path(settings.POSTER_CACHE_DIR)
    path = folder / hashlib.sha256(url.encode()).hexdigest()
    if not path.exists():
        try:
            response = requests.get(url, timeout=10, allow_redirects=False)
            response.raise_for_status()
        except requests.RequestException as error:
            logger.warning("Cover fetch failed: %s", type(error).__name__)
            return HttpResponseRedirect(url)
        data = response.content
        if len(data) > MAX_FILE or not _sniff(data):
            return HttpResponseRedirect(url)
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        _evict(folder, settings.POSTER_CACHE_MB * 1024 * 1024)
    else:
        path.touch()
    with path.open("rb") as handle:
        kind = _sniff(handle.read(8))
    served = FileResponse(path.open("rb"), content_type=kind)
    served["Cache-Control"] = "public, max-age=2592000"
    return served
