"""Now playing display, the Connections page and cover art."""

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from listens import covers, now
from listens.importers import ADAPTERS
from listens.ingest import name_key
from listens.models import Listen, ListenSource, Release, Track
from listens.reactions import REACTIONS
from listens.views import _own

CACHE = "private, max-age=86400"


def _card(request):
    """Context for the now playing card: live track, else the last listen."""
    row = now.current(request.user)
    ctx = {"row": row, "last": None, "reactions": REACTIONS}
    if row:
        track = Track.objects.filter(
            user=request.user, key=name_key(row.artist, row.track)
        ).first()
        ctx |= {"track": track, "progress": now.progress(row), "title": row.track}
        ctx["cover_id"] = track.release_id if track else None
    else:
        last = (
            Listen.objects.filter(user=request.user, deleted_at=None)
            .select_related("song")
            .first()
        )
        ctx |= {
            "last": last,
            "title": last.track if last else "",
            "cover_id": last.song.release_id if last and last.song else None,
        }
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
    """Just the card, polled by the display."""
    _own(request, username)
    return render(request, "listens/_now_card.html", _card(request))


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
            "adapters": ADAPTERS,
            "endpoint": request.build_absolute_uri("/1/").rstrip("/"),
            "lastfm": bool(settings.LASTFM_API_KEY and settings.LASTFM_USER),
            "listenbrainz": bool(
                settings.LISTENBRAINZ_TOKEN and settings.LISTENBRAINZ_USER
            ),
            "navidrome": bool(settings.NAVIDROME_URL and settings.NAVIDROME_API_KEY),
            "playing": now.current(request.user),
            "now": timezone.now(),
            "section": "connections",
            "tab": "connections",
        },
    )


@login_required
def cover(request, username, pk):
    """Album art: from Navidrome through this server, else a stored archive URL."""
    _own(request, username)
    release = get_object_or_404(Release, pk=pk, user=request.user)
    if release.cover_url:
        return HttpResponseRedirect(release.cover_url)
    try:
        found = covers.navidrome_image(release)
    except (requests.RequestException, ValueError):
        found = None
    if not found:
        raise Http404
    response = HttpResponse(found[0], content_type=found[1])
    response["Cache-Control"] = CACHE
    return response
