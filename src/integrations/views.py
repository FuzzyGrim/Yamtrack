"""Contains views for importing and exporting media data from various sources."""

import json
import logging
import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apikeys.auth import webhook_user
from app import helpers as app_helpers
from integrations import exports, exports_full, exports_services, tasks
from integrations.imports import anilist, helpers, simkl, trakt
from integrations.models import SyncSettings
from integrations.webhooks import emby, jellyfin, kodi, plex

logger = logging.getLogger(__name__)


def _mode(request):
    """Return the import mode, marked as a preview when that box is ticked."""
    mode = request.POST["mode"]
    once = request.POST.get("frequency", "once") == "once"
    return f"{mode}:preview" if request.POST.get("preview") and once else mode


def _connected(request, service, token):
    """Keep the token for writing back, and switch writing to that service on."""
    prefs, _created = SyncSettings.objects.get_or_create(user=request.user)
    prefs.tokens[service] = token
    setattr(prefs, f"{service}_push", True)
    prefs.save()
    messages.success(
        request, _("%(service)s connected.") % {"service": service.title()}
    )
    return redirect("sync_settings")


@require_POST
def trakt_oauth(request):
    """View for initiating Trakt OAuth2 authorization flow."""
    redirect_uri = app_helpers.build_absolute_app_url(
        request,
        reverse("import_trakt_private"),
    )
    url = "https://trakt.tv/oauth/authorize"
    state = {
        "mode": _mode(request),
        "frequency": request.POST["frequency"],
        "time": request.POST["time"],
        "redirect_uri": redirect_uri,
        "push": bool(request.POST.get("push")),
    }
    state_token = secrets.token_urlsafe(32)
    request.session[state_token] = state
    return redirect(
        f"{url}?{
            urlencode(
                {
                    'client_id': settings.TRAKT_API,
                    'redirect_uri': redirect_uri,
                    'response_type': 'code',
                    'state': state_token,
                }
            )
        }",
    )


@require_GET
def import_trakt_private(request):
    """View for handling Trakt OAuth2 callback and scheduling private import."""
    state_token = request.GET.get("state")
    state = request.session.get(state_token)
    if not state:
        messages.error(request, _("Invalid or expired Trakt authorization request."))
        return redirect("import_data")

    if not request.GET.get("code"):
        messages.error(request, _("Trakt authorization failed."))
        return redirect("import_data")

    redirect_uri = state.get("redirect_uri") or app_helpers.build_absolute_app_url(
        request,
        reverse("import_trakt_private"),
    )
    oauth_callback = trakt.handle_oauth_callback(request, redirect_uri=redirect_uri)
    enc_token = helpers.encrypt(oauth_callback["refresh_token"])
    if state.get("push"):
        request.session.pop(state_token, None)
        return _connected(request, "trakt", enc_token)

    frequency = state["frequency"]
    mode = state["mode"]
    import_time = state["time"]

    if frequency == "once":
        tasks.import_trakt.delay(
            token=enc_token,
            user_id=request.user.id,
            mode=mode,
            username=oauth_callback["username"],
            redirect_uri=redirect_uri,
        )
        messages.info(
            request, _("The task to import media from Trakt has been queued.")
        )
    else:
        helpers.create_import_schedule(
            oauth_callback["username"],
            request,
            mode,
            frequency,
            import_time,
            "Trakt",
            task_kwargs={"token": enc_token, "redirect_uri": redirect_uri},
        )
    request.session.pop(state_token, None)
    return redirect("import_data")


@require_POST
def import_trakt_public(request):
    """View for importing Trakt data using public username."""
    username = request.POST.get("user")
    if not username:
        messages.error(request, _("Trakt username is required."))
        return redirect("import_data")

    mode = _mode(request)
    frequency = request.POST["frequency"]
    import_time = request.POST["time"]

    if frequency == "once":
        tasks.import_trakt.delay(
            user_id=request.user.id,
            mode=mode,
            username=username,
        )
        messages.info(
            request, _("The task to import media from Trakt has been queued.")
        )
    else:
        helpers.create_import_schedule(
            username=username,
            request=request,
            mode=mode,
            frequency=frequency,
            import_time=import_time,
            source="Trakt",
        )
    return redirect("import_data")


@require_POST
def import_trakt_export(request):
    """View for importing Trakt data from an exported zip file."""
    file = request.FILES.get("trakt_export_zip")

    if not file:
        messages.error(request, _("Trakt export zip file is required."))
        return redirect("import_data")

    mode = _mode(request)
    tasks.import_trakt.delay(
        user_id=request.user.id,
        mode=mode,
        file=file,
    )
    messages.info(
        request,
        _("The task to import media from Trakt export file has been queued."),
    )
    return redirect("import_data")


@require_POST
def simkl_oauth(request):
    """View for initiating the SIMKL OAuth2 authorization flow."""
    redirect_uri = app_helpers.build_absolute_app_url(
        request,
        reverse("import_simkl_private"),
    )
    url = "https://simkl.com/oauth/authorize"

    state = {
        "mode": _mode(request),
        "frequency": request.POST["frequency"],
        "time": request.POST["time"],
        "push": bool(request.POST.get("push")),
    }
    state_token = secrets.token_urlsafe(32)
    request.session[state_token] = state

    return redirect(
        f"{url}?{
            urlencode(
                {
                    'client_id': settings.SIMKL_ID,
                    'redirect_uri': redirect_uri,
                    'response_type': 'code',
                    'state': state_token,
                }
            )
        }",
    )


@require_GET
def import_simkl_private(request):
    """View for getting the SIMKL OAuth2 token."""
    oauth_callback = simkl.get_token(request)
    enc_token = helpers.encrypt(oauth_callback["access_token"])
    state_token = request.GET["state"]
    if request.session[state_token].get("push"):
        return _connected(request, "simkl", enc_token)

    frequency = request.session[state_token]["frequency"]
    mode = request.session[state_token]["mode"]
    import_time = request.session[state_token]["time"]

    if frequency == "once":
        tasks.import_simkl.delay(token=enc_token, user_id=request.user.id, mode=mode)
        messages.info(
            request, _("The task to import media from Simkl has been queued.")
        )
    else:
        helpers.create_import_schedule(
            oauth_callback["username"],
            request,
            mode,
            frequency,
            import_time,
            "SIMKL",
            task_kwargs={"token": enc_token},
        )

    return redirect("import_data")


@require_POST
def import_mal(request):
    """View for importing anime and manga data from MyAnimeList."""
    username = request.POST.get("user")
    if not username:
        messages.error(request, _("MyAnimeList username is required."))
        return redirect("import_data")

    mode = _mode(request)
    frequency = request.POST["frequency"]

    if frequency == "once":
        tasks.import_mal.delay(username=username, user_id=request.user.id, mode=mode)
        messages.info(
            request,
            _("The task to import media from MyAnimeList has been queued."),
        )
    else:
        import_time = request.POST["time"]
        helpers.create_import_schedule(
            username,
            request,
            mode,
            frequency,
            import_time,
            "MyAnimeList",
        )
    return redirect("import_data")


@require_POST
def anilist_oauth(request):
    """Initiate AniList OAuth flow."""
    redirect_uri = app_helpers.build_absolute_app_url(
        request,
        reverse("import_anilist_private"),
    )
    url = "https://anilist.co/api/v2/oauth/authorize"
    state = {
        "mode": _mode(request),
        "frequency": request.POST["frequency"],
        "time": request.POST["time"],
        "push": bool(request.POST.get("push")),
    }

    state_token = secrets.token_urlsafe(32)
    request.session[state_token] = state

    return redirect(
        f"{url}?{
            urlencode(
                {
                    'client_id': settings.ANILIST_ID,
                    'redirect_uri': redirect_uri,
                    'response_type': 'code',
                    'state': state_token,
                }
            )
        }",
    )


@require_GET
def import_anilist_private(request):
    """View for getting the AniList OAuth2 token."""
    oauth_callback = anilist.get_token(request)
    enc_token = helpers.encrypt(oauth_callback["access_token"])
    state_token = request.GET["state"]
    username = oauth_callback["username"]

    if not username:
        messages.error(request, _("AniList username is required."))
        return redirect("import_data")

    if request.session[state_token].get("push"):
        return _connected(request, "anilist", enc_token)

    frequency = request.session[state_token]["frequency"]
    mode = request.session[state_token]["mode"]
    import_time = request.session[state_token]["time"]

    if frequency == "once":
        tasks.import_anilist.delay(
            user_id=request.user.id,
            mode=mode,
            username=username,
            token=enc_token,
        )
        messages.info(request, _("AniList import queued."))
    else:
        helpers.create_import_schedule(
            username=username,
            request=request,
            mode=mode,
            frequency=frequency,
            import_time=import_time,
            source="AniList",
            task_kwargs={"token": enc_token},
        )
    return redirect("import_data")


@require_POST
def import_anilist_public(request):
    """View for importing anime and manga data from AniList."""
    username = request.POST.get("user")
    if not username:
        messages.error(request, _("AniList username is required."))
        return redirect("import_data")

    mode = _mode(request)
    frequency = request.POST["frequency"]
    import_time = request.POST["time"]

    if frequency == "once":
        tasks.import_anilist.delay(
            user_id=request.user.id,
            mode=mode,
            username=username,
        )
        messages.info(request, _("AniList import queued."))
    else:
        helpers.create_import_schedule(
            username=username,
            request=request,
            mode=mode,
            frequency=frequency,
            import_time=import_time,
            source="AniList",
        )
    return redirect("import_data")


@require_POST
def import_kitsu(request):
    """View for importing anime and manga data from Kitsu by user ID."""
    kitsu_id = request.POST.get("user")
    if not kitsu_id:
        messages.error(request, _("Kitsu user ID is required."))
        return redirect("import_data")

    mode = _mode(request)
    frequency = request.POST["frequency"]

    if frequency == "once":
        tasks.import_kitsu.delay(username=kitsu_id, user_id=request.user.id, mode=mode)
        messages.info(
            request, _("The task to import media from Kitsu has been queued.")
        )
    else:
        import_time = request.POST["time"]
        helpers.create_import_schedule(
            kitsu_id,
            request,
            mode,
            frequency,
            import_time,
            "Kitsu",
        )
    return redirect("import_data")


@require_POST
def import_yamtrack(request):
    """View for importing anime and manga data from Yamtrack CSV."""
    file = request.FILES.get("yamtrack_csv")

    if not file:
        messages.error(request, _("MediaLedger CSV file is required."))
        return redirect("import_data")

    mode = _mode(request)
    tasks.import_yamtrack.delay(
        file=request.FILES["yamtrack_csv"],
        user_id=request.user.id,
        mode=mode,
    )
    messages.info(
        request,
        _("The task to import media from MediaLedger CSV file has been queued."),
    )
    return redirect("import_data")


@require_POST
def import_hltb(request):
    """View for importing game date from HowLongToBeat."""
    file = request.FILES.get("hltb_csv")

    if not file:
        messages.error(request, _("HowLongToBeat CSV file is required."))
        return redirect("import_data")

    mode = _mode(request)
    tasks.import_hltb.delay(
        file=request.FILES["hltb_csv"],
        user_id=request.user.id,
        mode=mode,
    )
    messages.info(
        request,
        _("The task to import media from HowLongToBeat CSV file has been queued."),
    )
    return redirect("import_data")


@require_POST
def import_jellyfin(request):
    """Queue the import of your Jellyfin watch history."""
    preview = ":preview" if request.POST.get("preview") else ""
    tasks.import_jellyfin.delay(user_id=request.user.id, mode=f"new{preview}")
    messages.info(
        request,
        _("The task to import your watch history from Jellyfin has been queued."),
    )
    return redirect("import_data")


@require_POST
def import_steam(request):
    """View for importing game data from Steam."""
    steam_id = request.POST.get("user")
    if not steam_id:
        messages.error(request, _("Steam ID is required."))
        return redirect("import_data")

    mode = _mode(request)
    frequency = request.POST["frequency"]

    if frequency == "once":
        tasks.import_steam.delay(username=steam_id, user_id=request.user.id, mode=mode)
        messages.info(
            request, _("The task to import media from Steam has been queued.")
        )
    else:
        import_time = request.POST["time"]
        helpers.create_import_schedule(
            steam_id,
            request,
            mode,
            frequency,
            import_time,
            "Steam",
        )
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts=None):
        return redirect(target)
    return redirect("import_data")


def import_imdb(request):
    """View for importing data from IMDB."""
    file = request.FILES.get("imdb_csv")

    if not file:
        messages.error(request, _("IMDB CSV file is required."))
        return redirect("import_data")

    mode = _mode(request)
    tasks.import_imdb.delay(
        file=request.FILES["imdb_csv"],
        user_id=request.user.id,
        mode=mode,
    )
    messages.info(
        request,
        _("The task to import media from IMDB CSV file has been queued."),
    )
    return redirect("import_data")


@require_POST
def import_goodreads(request):
    """View for importing books data from GoodReads CSV."""
    file = request.FILES.get("goodreads_csv")

    if not file:
        messages.error(request, _("GoodReads CSV file is required."))
        return redirect("import_data")

    mode = _mode(request)
    tasks.import_goodreads.delay(
        file=request.FILES["goodreads_csv"],
        user_id=request.user.id,
        mode=mode,
    )
    messages.info(
        request,
        _("The task to import media from GoodReads CSV file has been queued."),
    )
    return redirect("import_data")


def _queue_csv(request, task, source):
    """Queue a one-off import of an uploaded CSV file."""
    file = request.FILES.get("csv")
    if not file:
        messages.error(
            request, _("%(source)s CSV file is required.") % {"source": source}
        )
    else:
        task.delay(file=file, user_id=request.user.id, mode=_mode(request))
        messages.info(
            request,
            _("The import from %(source)s has been queued.") % {"source": source},
        )
    return redirect("import_data")


@require_POST
def import_letterboxd(request):
    """View for importing a Letterboxd diary."""
    return _queue_csv(request, tasks.import_letterboxd, "Letterboxd")


@require_POST
def import_storygraph(request):
    """View for importing a StoryGraph export."""
    return _queue_csv(request, tasks.import_storygraph, "StoryGraph")


@require_GET
def export_csv(request):
    """View for exporting all media data to a CSV file."""
    now = timezone.localtime()
    yamtrack = "yamtrack" in request.GET
    name = "medialedger_yamtrack" if yamtrack else "medialedger"
    response = StreamingHttpResponse(
        streaming_content=exports.generate_rows(request.user, yamtrack=yamtrack),
        content_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}_{now}.csv"'},
    )
    logger.info("User %s started CSV export", request.user.username)
    return response


@require_GET
def export_service(request, service):
    """Download a file another service can import."""
    if service == "full":
        body = exports_full.full_zip(request.user)
        name, kind = "medialedger_full.zip", "application/zip"
    elif service == "letterboxd":
        body = exports_services.letterboxd_csv(request.user)
        name, kind = "letterboxd.csv", "text/csv"
    elif service == "simkl":
        body = exports_services.simkl_csv(request.user)
        name, kind = "simkl.csv", "text/csv"
    elif service == "goodreads":
        body = exports_services.goodreads_csv(request.user)
        name, kind = "goodreads.csv", "text/csv"
    elif service in ("mal-anime", "mal-manga"):
        body = exports_services.mal_xml(request.user, service.removeprefix("mal-"))
        name, kind = f"{service}.xml", "application/xml"
    else:
        raise Http404
    return HttpResponse(
        body,
        content_type=kind,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@login_not_required
@csrf_exempt
@require_POST
def jellyfin_webhook(request, token):
    """Handle Jellyfin webhook notifications for media playback."""
    user = webhook_user(token)
    if user is None:
        logger.warning("Could not process Jellyfin webhook: invalid token")
        return HttpResponse(status=401)

    # Attach User instance so history_user_id is populated
    request.user = user
    data = request.body
    if not data:
        logger.warning("Missing payload in Jellyfin webhook request")
        return HttpResponse("Missing payload", status=400)

    payload = json.loads(data)
    processor = jellyfin.JellyfinWebhookProcessor()
    processor.process_payload(payload, user)
    return HttpResponse(status=200)


@login_not_required
@csrf_exempt
@require_POST
def kodi_webhook(request, token):
    """Handle Kodi scrobbles sent in the Jellyfin webhook shape."""
    user = webhook_user(token)
    if user is None:
        logger.warning("Could not process Kodi webhook: invalid token")
        return HttpResponse(status=401)
    request.user = user
    try:
        payload = json.loads(request.body)
        kodi.KodiWebhookProcessor().process_payload(payload, user)
    except (ValueError, AttributeError, TypeError, KeyError):
        return HttpResponse("Bad payload", status=400)
    return HttpResponse(status=200)


@login_not_required
@csrf_exempt
@require_POST
def plex_webhook(request, token):
    """Handle Plex webhook notifications for media playback."""
    user = webhook_user(token)
    if user is None:
        logger.warning("Could not process Plex webhook: invalid token")
        return HttpResponse(status=401)

    # Attach User instance so history_user_id is populated
    request.user = user

    # https://support.plex.tv/hc/en-us/articles/115002267687-Webhooks
    # As stated above, the payload is sent in JSON format inside a multipart
    # HTTP POST request. For the media.play and media.rate events, a second part of
    # the POST request contains a JPEG thumbnail for the media.

    data = request.POST.get("payload")
    if not data:
        logger.warning("Missing payload in Plex webhook request")
        return HttpResponse(_("Missing payload"), status=400)

    payload = json.loads(data)
    processor = plex.PlexWebhookProcessor()
    processor.process_payload(payload, user)
    return HttpResponse(status=200)


@login_not_required
@csrf_exempt
@require_POST
def emby_webhook(request, token):
    """Handle Emby webhook notifications for media playback."""
    user = webhook_user(token)
    if user is None:
        logger.warning("Could not process Emby webhook: invalid token")
        return HttpResponse(status=401)

    # Attach User instance so history_user_id is populated
    request.user = user

    # The payload is sent in JSON format inside a multipart
    # HTTP POST request.

    data = request.POST.get("data")
    if not data:
        logger.warning("Missing payload in Emby webhook request")
        return HttpResponse(_("Missing payload"), status=400)

    payload = json.loads(data)
    processor = emby.EmbyWebhookProcessor()
    processor.process_payload(payload, user)
    return HttpResponse(status=200)
