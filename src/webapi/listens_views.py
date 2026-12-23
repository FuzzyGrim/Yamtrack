"""Listen history, what is playing now, and adding or deleting single listens."""

from datetime import UTC, datetime

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apikeys.scopes import requires_scope
from listens import editing, entities, now
from listens.entities import split_artists
from listens.ingest import name_key
from listens.models import Track
from webapi.helpers import error, user_listens
from webapi.params import (
    bad_params,
    body_data,
    envelope,
    id_field,
    id_filter,
    in_range,
    int_param,
    page_params,
    time_range,
)
from webapi.serializers import full_models, image_list, listen_item


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def listens(request):
    """Newest-first listens, paged, filtered by timeframe and one id."""
    page, limit, offset = page_params(request)
    qs = in_range(user_listens(request.api_caller.user), *time_range(request))
    qs = id_filter(request, qs, ("track_id", "album_id", "artist_id"))
    rows = (
        qs.select_related("song")
        .prefetch_related("song__artists")
        .order_by("-listened_at", "-pk")[offset : offset + limit]
    )
    return envelope([listen_item(row) for row in rows], qs.count(), page, limit)


@login_not_required
@requires_scope("library:write")
@require_POST
@bad_params
def add_listen(request):
    """Record a listen of a known track: track_id, unix and optional client."""
    data = body_data(request)
    user = request.api_caller.user
    track = Track.objects.filter(user=user, pk=id_field(data, "track_id")).first()
    if track is None:
        return error(404, "track with specified id could not be found")
    unix = id_field(data, "unix")
    if unix > timezone.now().timestamp():
        return error(400, "unix cannot be in the future")
    client = data.get("client")
    client = client if isinstance(client, str) and client else "Koito Web UI"
    editing.add_listen(track, datetime.fromtimestamp(unix, tz=UTC), client)
    return HttpResponse(status=201)


@login_not_required
@requires_scope("library:write")
@require_http_methods(["DELETE"])
@bad_params
def delete_listen(request):
    """Delete the listen of ?track_id at ?unix."""
    track_id, unix = int_param(request, "track_id"), int_param(request, "unix", 2**38)
    if not track_id or not unix:
        return error(400, "track_id and unix are required")
    when = datetime.fromtimestamp(unix, tz=UTC)
    editing.delete_listen(request.api_caller.user, track_id, when)
    return HttpResponse(status=204)


def _playing_track(user, row):
    """Return the full Track for a now-playing row (zero values when unknown)."""
    if row is not None:
        track = entities.find(Track, user, name_key(row.artist, row.track))
        found = full_models(user, "tracks", [track.pk] if track else [])
        if found:
            return found[0]
    names = (split_artists(row.artist) or [row.artist]) if row else None
    return {
        "id": 0,
        "title": row.track if row else "",
        "artists": [{"id": 0, "name": n} for n in names] if names else None,
        "musicbrainz_id": None,
        "listen_count": 0,
        "duration": (row.track_ms or 0) // 1000 if row else 0,
        "image": image_list("albums", None)
        if row
        else dict.fromkeys(("xs", "small", "medium", "large", "xl"), ""),
        "album_id": 0,
        "time_listened": 0,
        "first_listen": 0,
        "all_time_rank": 0,
    }


@login_not_required
@requires_scope("listens:read")
@require_GET
def now_playing(request):
    """Return the track playing right now, or currently_playing false."""
    user = request.api_caller.user
    row = now.current(user)
    return JsonResponse(
        {
            "currently_playing": row is not None,
            "started_at": int(row.started_at.timestamp()) if row else 0,
            "track": _playing_track(user, row),
        }
    )
