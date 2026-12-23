"""Say which household profiles watched what Jellyfin reported."""

import requests
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from app.providers.services import ProviderAPIError
from integrations.models import WatchPrompt
from integrations.webhooks.jellyfin import JellyfinWebhookProcessor
from users.models import WhoWatchedChoices


@require_http_methods(["GET", "POST"])
def who_watched(request):
    """List the open questions; answer one by ticking profiles."""
    user = request.user
    profiles = list(user.sub_accounts.order_by("username"))
    # in "ask" mode the play is already mine; in "hold" mode I am a choice too
    if user.jellyfin_who_watched == WhoWatchedChoices.HOLD:
        profiles.insert(0, user)
    if request.method == "POST":
        prompt = get_object_or_404(
            WatchPrompt, pk=request.POST.get("prompt") or 0, user=user
        )
        picked = set(request.POST.getlist("profile"))
        try:
            for person in profiles:
                if str(person.pk) in picked:
                    JellyfinWebhookProcessor().replay(
                        prompt.payload, person, prompt.watched_at
                    )
        except (ProviderAPIError, requests.RequestException):
            messages.error(request, _("The provider did not answer. Try again."))
        else:
            prompt.delete()
        return redirect("who_watched")
    return render(
        request,
        "integrations/who_watched.html",
        {
            "prompts": WatchPrompt.objects.filter(user=user),
            "profiles": profiles,
            "mode": user.jellyfin_who_watched,
        },
    )
