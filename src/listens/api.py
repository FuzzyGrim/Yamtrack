"""ListenBrainz-compatible endpoints so Navidrome and scrobblers can submit here."""

import json

from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apikeys.auth import resolve
from apikeys.scopes import requires_scope
from listens import now, parsers, relay
from listens.ingest import record

MAX_BODY = 10 * 1024 * 1024
MAX_LISTENS = 1000
LISTEN_TYPES = {"single", "import", "playing_now"}


def _user(request):
    """Return the user for the request's credentials, or None."""
    caller = getattr(request, "api_caller", None) or resolve(request)
    return caller.user if caller else None


def _error(code, message):
    return JsonResponse({"code": code, "error": message}, status=code)


@login_not_required
@require_GET
def validate_token(request):
    """Tell a client whether its token is good (needs listens:submit)."""
    caller = resolve(request)
    if caller is None or "listens:submit" not in caller.scopes:
        return JsonResponse({"code": 200, "message": "Token invalid.", "valid": False})
    user = caller.user
    return JsonResponse(
        {
            "code": 200,
            "message": "Token valid.",
            "valid": True,
            "user_name": user.username,
        }
    )


@login_not_required
@csrf_exempt
@requires_scope("listens:submit")
@require_POST
def submit_listens(request):  # noqa: PLR0911
    """Accept single, import and playing_now submissions."""
    user = _user(request)
    if user is None:
        return _error(401, "Invalid authorization token.")
    if len(request.body) > MAX_BODY:
        return _error(413, "Payload too large.")
    try:
        body = json.loads(request.body)
        kind = body["listen_type"]
        payload = body["payload"]
        if kind not in LISTEN_TYPES or not isinstance(payload, list):
            raise ValueError  # noqa: TRY301
    except (ValueError, KeyError, TypeError, RecursionError):
        return _error(400, "Invalid JSON: needs listen_type and payload.")
    if kind == "playing_now":
        now.store(user, payload, request.headers.get("User-Agent", "")[:60])
        relay.forward(user, request.body)
        return JsonResponse({"status": "ok"})
    if len(payload) > MAX_LISTENS:
        return _error(400, f"At most {MAX_LISTENS} listens per request.")
    try:
        rows = [parsers.listenbrainz(item) for item in payload]
    except ValueError:
        rows = [None]
    if None in rows:
        return _error(
            400, "Every listen needs listened_at, artist_name and track_name."
        )
    for row in rows:
        client = row["client"] or request.headers.get("User-Agent", "")[:60]
        record(user, f"submit:{client}", **{**row, "client": client})
    return JsonResponse({"status": "ok"})


@login_not_required
@requires_scope("listens:read")
@require_GET
def playing_now(request, username):
    """ListenBrainz-style GET of what a user is playing. Needs that user's token."""
    user = _user(request)
    if user is None or user.username.lower() != username.lower():
        return _error(401, "Invalid authorization token.")
    listens = [
        {
            "playing_now": True,
            "track_metadata": {
                "artist_name": row.artist,
                "track_name": row.track,
                "release_name": row.release,
                "additional_info": {"media_player": row.source},
            },
        }
        for row in now.active(user)
    ]
    return JsonResponse(
        {
            "payload": {
                "count": len(listens),
                "listens": listens,
                "playing_now": True,
                "user_id": user.username,
            }
        }
    )
