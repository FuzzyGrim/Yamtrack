"""REST and settings-page views for API keys."""

import json

from django.contrib.auth.decorators import login_not_required, login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apikeys.models import ApiKey
from apikeys.scopes import CALENDAR_SCOPE, DEFAULT_SCOPES, SCOPES, requires_scope

CALENDAR_NAME = "Calendar feeds"


def _json_object(request):
    """Return the request body as a dict, or None when it is not a JSON object."""
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@login_not_required
@csrf_exempt
@requires_scope("profile:read")
@require_GET
def whoami(request):
    """Describe the caller: user, key name and id, scopes and expiry."""
    caller = request.api_caller
    key = caller.key
    return JsonResponse(
        {
            "user": caller.user.username,
            "key_name": key.name if key else None,
            "key_id": key.key_id if key else None,
            "scopes": list(caller.scopes),
            "expires_at": key.expires_at.isoformat()
            if key and key.expires_at
            else None,
        }
    )


def _grant_denied(caller, scopes):
    """Return a 403 when caller may not grant scopes, else None.

    A key grants only scopes it holds; keys:manage needs a session or the command.
    """
    if not set(scopes) <= set(caller.scopes):
        return JsonResponse(
            {"error": "a key cannot grant scopes it lacks", "scopes": caller.scopes},
            status=403,
        )
    if "keys:manage" in scopes and caller.key is not None:
        return JsonResponse(
            {
                "error": "keys:manage needs a session or the apikey command",
                "scope": "keys:manage",
            },
            status=403,
        )
    return None


@login_not_required
@csrf_exempt
@requires_scope("keys:manage")
@require_http_methods(["GET", "POST"])
def apikey_collection(request):
    """List keys (GET), or create one (POST) and return its secret once."""
    user = request.api_caller.user
    if request.method == "GET":
        return JsonResponse(
            {"apikeys": [key.as_dict() for key in user.api_keys.order_by("id")]}
        )
    body = _json_object(request)
    if body is None:
        return JsonResponse({"error": "expected a JSON object"}, status=400)
    name = str(body.get("name", body.get("label", ""))).strip()
    if not 0 < len(name) <= 80:  # noqa: PLR2004
        return JsonResponse({"error": "name must be 1 to 80 characters"}, status=400)
    scopes = body.get("scopes", list(DEFAULT_SCOPES))
    if not isinstance(scopes, list) or any(scope not in SCOPES for scope in scopes):
        return JsonResponse(
            {"error": "unknown scope", "scopes": list(SCOPES)}, status=400
        )
    denied = _grant_denied(request.api_caller, scopes)
    if denied is not None:
        return denied
    obj, plaintext = ApiKey.issue(user, name, scopes)
    public = obj.as_dict()
    # "id", "label" and "created_at" are what Koito clients read.
    return JsonResponse(
        {
            "apikey": public,
            "key": plaintext,
            "id": obj.pk,
            "label": obj.name,
            "created_at": public["created_at"],
        },
        status=201,
    )


@login_not_required
@csrf_exempt
@requires_scope("keys:manage")
@require_http_methods(["PATCH", "DELETE"])
def apikey_detail(request, pk):
    """Rename (PATCH label) or revoke (DELETE) one of the caller's keys."""
    key = request.api_caller.user.api_keys.filter(pk=pk).first()
    if key is None:
        return JsonResponse({"error": "not found"}, status=404)
    if request.method == "PATCH":
        body = _json_object(request) or {}
        name = str(body.get("label", body.get("name", ""))).strip()
        if not 0 < len(name) <= 80:  # noqa: PLR2004
            return JsonResponse({"error": "label is required"}, status=400)
        key.name = name
        key.save(update_fields=["name"])
    elif key.revoked_at is None:
        key.revoked_at = timezone.now()
        key.save(update_fields=["revoked_at"])
    return HttpResponse(status=204)


@login_required
@require_http_methods(["GET", "POST"])
def settings_page(request):
    """Show keys. POST creates one; its secret shows once, on the next GET."""
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:80]
        scopes = [s for s in request.POST.getlist("scopes") if s in SCOPES]
        if name:
            _, plaintext = ApiKey.issue(request.user, name, scopes or DEFAULT_SCOPES)
            request.session["apikey_once"] = plaintext
        return redirect("apikeys_settings")
    calendar_key = request.session.pop("calendar_once", None)
    feeds = [
        (label, request.build_absolute_uri(reverse(route, args=[calendar_key])))
        for label, route in (
            ("Releases", "download_calendar"),
            ("Plans", "ml_plans_ics"),
            ("Events", "ml_events_ics"),
        )
        if calendar_key
    ]
    return render(
        request,
        "apikeys/settings.html",
        {
            "calendar_feeds": feeds,
            "has_calendar_key": any(
                k.is_active and CALENDAR_SCOPE in k.scopes
                for k in request.user.api_keys.all()
            ),
            "keys": request.user.api_keys.order_by("-id"),
            "once": request.session.pop("apikey_once", None),
            "scope_choices": SCOPES,
            "default_scopes": DEFAULT_SCOPES,
        },
    )


@login_required
@require_POST
def settings_calendar(request):
    """Revoke the calendar link and, unless asked only to revoke, make a new one."""
    request.user.api_keys.filter(name=CALENDAR_NAME, revoked_at__isnull=True).update(
        revoked_at=timezone.now()
    )
    if request.POST.get("action") != "revoke":
        _, plaintext = ApiKey.issue(request.user, CALENDAR_NAME, [CALENDAR_SCOPE])
        request.session["calendar_once"] = plaintext
    return redirect(reverse("apikeys_settings") + "#calendar")


@login_required
@require_POST
def settings_revoke(request, pk):
    """Revoke one of the caller's keys from the settings page."""
    request.user.api_keys.filter(pk=pk, revoked_at__isnull=True).update(
        revoked_at=timezone.now()
    )
    return redirect("apikeys_settings")
