"""Listen history download in Koito's export format, version 1 (scope listens:read)."""

import json
from datetime import UTC

from django.contrib.auth.decorators import login_not_required
from django.http import StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apikeys.scopes import requires_scope
from listens.entities import split_artists
from webapi.helpers import user_listens

RFC3339 = "%Y-%m-%dT%H:%M:%SZ"


def _aliases(name):
    """Return Koito's alias list for one name."""
    return [{"alias": name, "source": "MediaLedger", "is_primary": True}]


def _listen(row):
    """Return one listen as a Koito export item."""
    song = row.song
    release = song.release if song else None
    artists = [(a.name, a.mbid) for a in song.artists.all()] if song else []
    if not artists:
        artists = [(name, "") for name in split_artists(row.artist) or [row.artist]]
    return {
        "listened_at": row.listened_at.astimezone(UTC).strftime(RFC3339),
        "client": row.client,
        "track": {
            "mbid": row.recording_mbid or None,
            "duration": (row.track_ms or 0) // 1000,
            "aliases": _aliases(row.track),
        },
        "album": {
            "image_url": release.cover_url if release else "",
            "mbid": (release.mbid or None) if release else None,
            "aliases": _aliases(row.release or row.track),
            "various_artists": False,
        },
        "artists": [
            {
                "image_url": "",
                "mbid": mbid or None,
                "is_primary": index == 0,
                "aliases": _aliases(name),
            }
            for index, (name, mbid) in enumerate(artists)
        ],
    }


def _stream(user):
    """Yield the export document piece by piece, so memory stays flat."""
    head = {
        "version": "1",
        "exported_at": timezone.now().strftime(RFC3339),
        "user": user.username,
    }
    yield json.dumps(head)[:-1] + ', "listens": ['
    rows = (
        user_listens(user)
        .select_related("song__release")
        .prefetch_related("song__artists")
        .order_by("listened_at", "pk")
    )
    for index, row in enumerate(rows.iterator(chunk_size=1000)):
        yield ("," if index else "") + json.dumps(_listen(row))
    yield "]}"


@login_not_required
@requires_scope("listens:read")
@require_GET
def export(request):
    """Download every listen as koito_export.json."""
    response = StreamingHttpResponse(
        _stream(request.api_caller.user), content_type="application/json"
    )
    response["Content-Disposition"] = 'attachment; filename="koito_export.json"'
    return response
