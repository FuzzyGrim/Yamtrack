"""Search the user's artists, albums and tracks (scope library:read)."""

from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from apikeys.scopes import requires_scope
from listens import entities
from webapi.helpers import error
from webapi.params import MAX_ID
from webapi.serializers import full_models

RESULTS_PER_KIND = 8
KINDS = ("artists", "albums", "tracks")


def _ids(user, q):
    """Return {kind: ids} matching q: a name fragment, or id:N."""
    if q.startswith("id:"):
        raw = q.removeprefix("id:")
        valid = raw.isascii() and raw.isdigit() and int(raw) <= MAX_ID
        return dict.fromkeys(KINDS, [int(raw)] if valid else [])
    found = entities.search(user, q, limit=RESULTS_PER_KIND)
    return {
        kind: [row.id for row in rows] for kind, rows in zip(KINDS, found, strict=True)
    }


@login_not_required
@requires_scope("library:read")
@require_GET
def search(request):
    """Up to 8 artists, albums and tracks matching q. Empty q is a 400."""
    q = request.GET.get("q", "").strip()
    if not q:
        return error(400, "q is required")
    user = request.api_caller.user
    return JsonResponse(
        {kind: full_models(user, kind, ids) for kind, ids in _ids(user, q).items()}
    )
