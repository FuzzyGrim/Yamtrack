"""The page where you choose what is written back to other services."""

import requests
from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from integrations import push
from integrations.imports.helpers import MediaImportError
from integrations.models import SyncSettings
from listens import covers, navidrome_sync
from relations.models import Franchise

FLAGS = ("jellyfin_push", "trakt_push", "simkl_push", "anilist_push", "lastfm_love")
# what can go wrong talking to another server
FAILURES = (requests.RequestException, ValueError, KeyError, MediaImportError)


@require_http_methods(["GET", "POST"])
def sync_settings(request):
    """Show and save the write-back choices. All of them start off."""
    prefs, _created = SyncSettings.objects.get_or_create(user=request.user)
    if request.method == "POST":
        for flag in FLAGS:
            setattr(prefs, flag, bool(request.POST.get(flag)))
        loved = request.POST.get("navidrome_loved", "")
        if loved in SyncSettings.Loved.values:
            prefs.navidrome_loved = loved
        prefs.save()
        messages.success(request, _("Settings updated."))
        return redirect("sync_settings")
    return render(
        request,
        "integrations/sync.html",
        {
            "prefs": prefs,
            "loved_choices": SyncSettings.Loved.choices,
            "connected": set(prefs.tokens),
            "jellyfin": bool(settings.JELLYFIN_URL),
            "navidrome": covers.configured(),
            # Jellyfin and Navidrome belong to the server owner
            "franchises": Franchise.objects.order_by("name")
            if request.user.is_superuser and settings.JELLYFIN_URL
            else [],
        },
    )


@require_POST
def sync_loved_now(request):
    """Run the loved-song sync for me straight away."""
    prefs = get_object_or_404(SyncSettings, user=request.user)
    try:
        done = navidrome_sync.sync_loved(request.user, prefs.navidrome_loved)
    except FAILURES:
        messages.error(request, _("Navidrome could not be reached."))
    else:
        messages.success(
            request,
            _("Loved songs: %(pulled)s from Navidrome, %(pushed)s to Navidrome.")
            % {"pulled": done.get("pulled", 0), "pushed": done.get("pushed", 0)},
        )
    return redirect("sync_settings")


@require_POST
def playlist(request):
    """Make a Navidrome playlist from the songs played in a date range."""
    post = request.POST
    start, end = parse_date(post.get("start", "")), parse_date(post.get("end", ""))
    name = post.get("name", "").strip()
    limit = post.get("limit", "")
    if not (name and start and end and start <= end and covers.configured()):
        messages.error(request, _("Give a name and a date range."))
        return redirect("sync_settings")
    try:
        added, missing = navidrome_sync.make_playlist(
            request.user,
            name,
            start,
            end,
            post.get("order", "plays"),
            int(limit) if limit.isdigit() and int(limit) else 50,
        )
    except FAILURES:
        messages.error(request, _("Navidrome could not be reached."))
    else:
        messages.success(
            request,
            _("Playlist made with %(added)s songs, %(missing)s not on the server.")
            % {"added": added, "missing": missing},
        )
    return redirect("sync_settings")


@require_POST
def collection(request, franchise_id):
    """Copy one franchise to a Jellyfin collection. Server owner only."""
    if request.user.is_superuser:
        franchise = get_object_or_404(Franchise, pk=franchise_id)
        try:
            count = push.franchise_to_collection(franchise)
        except FAILURES:
            messages.error(request, _("Jellyfin could not be reached."))
        else:
            messages.success(
                request,
                _("%(name)s: %(n)s titles are in the Jellyfin collection.")
                % {"name": franchise.name, "n": count},
            )
    return redirect("sync_settings")
