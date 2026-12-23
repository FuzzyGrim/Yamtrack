"""Top tracks, albums and artists over a timeframe (scope listens:read)."""

from django.contrib.auth.decorators import login_not_required
from django.views.decorators.http import require_GET

from apikeys.scopes import requires_scope
from listens.models import Release
from webapi.helpers import user_listens
from webapi.params import (
    bad_params,
    envelope,
    id_filter,
    in_range,
    int_param,
    page_params,
    time_range,
)
from webapi.serializers import ranked


def _top(request, kind):
    """Return one page of the top list for kind."""
    user = request.api_caller.user
    page, limit, offset = page_params(request)
    qs = in_range(user_listens(user), *time_range(request))
    if kind == "tracks":
        qs = id_filter(request, qs, ("album_id", "artist_id"))
    elif kind == "albums" and (artist := int_param(request, "artist_id")):
        # Albums credited to the artist, not albums they only guest on.
        albums = Release.objects.filter(user=user, artists__id=artist)
        qs = qs.filter(song__release__in=albums)
    items, total = ranked(user, kind, qs, offset, limit)
    return envelope(items, total, page, limit)


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def top_tracks(request):
    """Most-played tracks, optionally of one album or artist."""
    return _top(request, "tracks")


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def top_albums(request):
    """Most-played albums, optionally of one artist."""
    return _top(request, "albums")


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def top_artists(request):
    """Most-played artists."""
    return _top(request, "artists")
