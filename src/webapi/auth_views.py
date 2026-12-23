"""Session login and logout, plus the two anonymous endpoints (config, health)."""

import json

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from webapi.helpers import error

DEFAULT_THEME = "dark"


def _credentials(request):
    """Return (username, password) from a JSON body, or from a form post."""
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data:
        data = request.POST
    return str(data.get("username", "")), str(data.get("password", ""))


@login_not_required
@require_POST
def login_view(request):
    """Check the credentials and start a session. Bad credentials give 401."""
    username, password = _credentials(request)
    user = None
    if username and password:
        user = authenticate(request, username=username, password=password)
    if user is None:
        return error(401, "invalid username or password")
    login(request, user)
    return JsonResponse({"user": {"username": user.username}})


@login_not_required
@require_POST
def logout_view(request):
    """End the session. Always 204."""
    logout(request)
    return HttpResponse(status=204)


@login_not_required
@require_GET
def config(request):  # noqa: ARG001
    """Return the server settings the web client needs."""
    return JsonResponse({"default_theme": DEFAULT_THEME})


@login_not_required
@require_GET
def health(request):  # noqa: ARG001
    """Return a liveness answer. Anonymous."""
    return JsonResponse({"status": "ok"})
