"""Connect the server's Last.fm account, so plays can be scrobbled to it."""

from urllib.parse import urlencode

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from integrations import provider_keys
from listens import outbox
from listens.accounts import sync_user

AUTH_URL = "https://www.last.fm/api/auth/"


def _allow(request):
    if not (request.user.is_superuser or request.user == sync_user()):
        raise PermissionDenied


@login_required
@require_POST
def connect(request):
    """Send the owner to Last.fm to approve this server."""
    _allow(request)
    if not (settings.LASTFM_API_KEY and settings.LASTFM_SECRET):
        messages.error(request, "Set the Last.fm API key and shared secret first.")
        return redirect("ml_connections", request.user.username)
    callback = request.build_absolute_uri(reverse("ml_lastfm_callback"))
    query = urlencode({"api_key": settings.LASTFM_API_KEY, "cb": callback})
    return redirect(f"{AUTH_URL}?{query}")


@login_required
@require_GET
def callback(request):
    """Swap the token Last.fm sent back for a session key and keep it encrypted."""
    _allow(request)
    token = request.GET.get("token", "")
    try:
        data = outbox.lastfm_call({"method": "auth.getSession", "token": token})
        key = data["session"]["key"]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        messages.error(request, "Last.fm did not accept the connection. Try again.")
    else:
        provider_keys.save("LASTFM_SESSION_KEY", key)
        provider_keys.apply()
        messages.success(request, "Last.fm connected. New plays will be scrobbled.")
    return redirect("ml_connections", request.user.username)
