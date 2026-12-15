"""Now playing display, the Connections page and cover art."""

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Count, Max
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import escape

from listens import covers, live
from listens.models import Listen, ListenSource, Release
from listens.reactions import REACTIONS
from listens.views import _own

MISS_SECONDS = 3600
CACHE = "private, max-age=86400"


def _card(request):
    """Context for the now playing page: every live item, else the last listen."""
    playing = live.items(request.user)
    ctx = {"items": playing, "reactions": REACTIONS}
    if not playing:
        ctx["last"] = (
            Listen.objects.filter(user=request.user, deleted_at=None)
            .select_related("song")
            .first()
        )
    return ctx


@login_required
def now_page(request, username):
    """Show a full-page display of what is playing; it refreshes itself."""
    _own(request, username)
    return render(
        request,
        "listens/now.html",
        {**_card(request), "section": "now", "tab": "now"},
    )


@login_required
def now_card(request, username):
    """Just the list, polled by the display."""
    _own(request, username)
    return render(request, "listens/_now_card.html", _card(request))


@login_required
def now_strip(request):
    """Render the Playing now strip for Home; it is empty when nothing plays."""
    return render(
        request, "listens/_now_strip.html", {"items": live.items(request.user)}
    )


@login_required
def now_art(request, kind, ident):
    """Serve a playing item's poster, fetched here so no key reaches the browser."""
    if kind == "cover" and ident.isdigit():
        return redirect("ml_cover", username=request.user.username, pk=int(ident))
    found = live.art(kind, ident)
    if not found:
        raise Http404
    response = HttpResponse(found[0], content_type=found[1])
    response["Cache-Control"] = CACHE
    return response


@login_required
def connections(request, username):
    """Where listens come from, what each source has sent, and how to add more."""
    _own(request, username)
    sources = (
        ListenSource.objects.filter(listen__user=request.user)
        .values("source")
        .annotate(n=Count("id"), last=Max("listen__listened_at"))
        .order_by("-last")
    )
    return render(
        request,
        "listens/connections.html",
        {
            "sources": sources,
            "endpoint": request.build_absolute_uri("/1/").rstrip("/"),
            "lastfm": bool(settings.LASTFM_API_KEY and settings.LASTFM_USER),
            "listenbrainz": bool(
                settings.LISTENBRAINZ_TOKEN and settings.LISTENBRAINZ_USER
            ),
            "navidrome": covers.configured(),
            "jellyfin": bool(settings.JELLYFIN_URL and settings.JELLYFIN_NOW_KEY),
            "playing": live.items(request.user),
            "now": timezone.now(),
            "section": "connections",
            "tab": "connections",
        },
    )


@login_required
def cover(request, username, pk):
    """Album art: stored URL, else Navidrome through this server, else a placeholder."""
    _own(request, username)
    release = get_object_or_404(Release, pk=pk, user=request.user)
    if release.cover_url:
        return HttpResponseRedirect(release.cover_url)
    miss = f"ml-cover-miss-{release.pk}"
    found = None
    if not cache.get(miss):
        try:
            found = covers.navidrome_image(release)
        except (requests.RequestException, ValueError):
            found = None
        if found is None:
            cache.set(miss, 1, MISS_SECONDS)  # do not ask Navidrome again for an hour
    if found:
        response = HttpResponse(found[0], content_type=found[1])
        response["Cache-Control"] = CACHE
        return response
    letter = escape((release.title[:1] or "?").upper())
    hue = sum(release.title.encode()) % 360
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f'<rect width="100" height="100" fill="hsl({hue} 25% 28%)"/>'
        '<text x="50" y="66" font-size="52" text-anchor="middle" '
        f'fill="hsl({hue} 30% 70%)" font-family="sans-serif">{letter}</text></svg>'
    )
    response = HttpResponse(svg, content_type="image/svg+xml")
    response["Cache-Control"] = "private, max-age=300"
    return response
