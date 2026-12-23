"""Write watches back to other services. Every target is off until chosen."""

import logging

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.translation import gettext as _

from app.models import Anime, Episode, Movie, Sources, Status
from app.providers.services import api_request
from catalog.models import ExternalId
from config.jobs import shared_task
from integrations.imports import helpers, jellyfin, trakt
from integrations.imports.helpers import MediaImportError
from integrations.models import SyncSettings

logger = logging.getLogger(__name__)

TIMEOUT = 30
GUARD = 600  # seconds a pushed Jellyfin item is ignored when its webhook echoes
ANILIST_STATUS = {
    Status.COMPLETED.value: "COMPLETED",
    Status.IN_PROGRESS.value: "CURRENT",
    Status.PLANNING.value: "PLANNING",
    Status.PAUSED.value: "PAUSED",
    Status.DROPPED.value: "DROPPED",
}


def echo_key(item_id):
    """Cache key the webhook checks to ignore a play we marked ourselves."""
    return f"ml_jf_push:{item_id}"


def _jf_post(path, **params):
    response = requests.post(
        settings.JELLYFIN_URL.rstrip("/") + path,
        params=params,
        headers={"Authorization": f'MediaBrowser Token="{settings.JELLYFIN_NOW_KEY}"'},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response


def _jf_account(user):
    """Return the Jellyfin user id tied to this user, or None."""
    name = jellyfin.jellyfin_name(user)
    if not (settings.JELLYFIN_URL and settings.JELLYFIN_NOW_KEY and name):
        return None
    accounts = {a["Name"].lower(): a["Id"] for a in jellyfin._get("/Users")}
    return accounts.get(name.lower())


def _jf_items(uid, kind):
    """Return {tmdb id: item} of one Jellyfin item type."""
    data = jellyfin._get(
        f"/Users/{uid}/Items",
        Recursive="true",
        IncludeItemTypes=kind,
        Fields="ProviderIds",
        EnableUserData="true",
    )
    return {
        str(i["ProviderIds"]["Tmdb"]): i
        for i in data.get("Items", [])
        if i.get("ProviderIds", {}).get("Tmdb")
    }


def to_jellyfin(user, media):
    """Mark the matching Jellyfin movie or episode as played."""
    item = media.item
    if item.source != Sources.TMDB.value or not (uid := _jf_account(user)):
        return False
    if isinstance(media, Movie):
        found = _jf_items(uid, "Movie").get(item.media_id)
    else:
        show = _jf_items(uid, "Series").get(item.media_id)
        episodes = show and jellyfin._get(
            f"/Shows/{show['Id']}/Episodes",
            season=item.season_number,
            userId=uid,
            enableUserData="true",
        ).get("Items", [])
        found = next(
            (e for e in episodes or [] if e.get("IndexNumber") == item.episode_number),
            None,
        )
    if not found or found.get("UserData", {}).get("Played"):
        return False
    cache.set(echo_key(found["Id"]), 1, GUARD)
    _jf_post(f"/Users/{uid}/PlayedItems/{found['Id']}")
    return True


def franchise_to_collection(franchise):
    """Create or fill the Jellyfin collection named after a franchise.

    Returns how many server titles are in it.
    """
    key = settings.JELLYFIN_API_KEY or settings.JELLYFIN_NOW_KEY
    if not (settings.JELLYFIN_URL and key):
        msg = _("Jellyfin is not configured on this server")
        raise MediaImportError(msg)
    works = franchise.members.values_list("work_id", flat=True)
    wanted = set(
        ExternalId.objects.filter(
            work_id__in=works, namespace__in=("tmdb:movie", "tmdb:tv")
        ).values_list("namespace", "value")
    )
    base = settings.JELLYFIN_URL.rstrip("/")
    headers = {"Authorization": f'MediaBrowser Token="{key}"'}

    def call(method, path, **params):
        reply = requests.request(
            method, base + path, params=params, headers=headers, timeout=TIMEOUT
        )
        reply.raise_for_status()
        return reply

    items = call(
        "get",
        "/Items",
        Recursive="true",
        IncludeItemTypes="Movie,Series",
        Fields="ProviderIds",
    ).json()["Items"]
    ids = [
        i["Id"]
        for i in items
        if (
            "tmdb:movie" if i["Type"] == "Movie" else "tmdb:tv",
            str(i.get("ProviderIds", {}).get("Tmdb")),
        )
        in wanted
    ]
    if not ids:
        return 0
    boxes = call("get", "/Items", Recursive="true", IncludeItemTypes="BoxSet").json()[
        "Items"
    ]
    box = next(
        (b for b in boxes if b["Name"].casefold() == franchise.name.casefold()), None
    )
    if box:
        call("post", f"/Collections/{box['Id']}/Items", ids=",".join(ids))
    else:
        call("post", "/Collections", name=franchise.name, ids=",".join(ids))
    return len(ids)


def _history_body(media):
    """Shape a watch the way Trakt and Simkl both take it."""
    item = media.item
    if item.source != Sources.TMDB.value:
        return None
    when = (media.end_date or timezone.now()).isoformat()
    ids = {"tmdb": int(item.media_id)}
    if isinstance(media, Movie):
        return {"movies": [{"watched_at": when, "ids": ids}]}
    episode = {"number": item.episode_number, "watched_at": when}
    season = {"number": item.season_number, "episodes": [episode]}
    return {"shows": [{"ids": ids, "seasons": [season]}]}


def _token(prefs, service):
    stored = prefs.tokens.get(service)
    return helpers.decrypt(stored) if stored else ""


def to_trakt(prefs, media):
    """Add the watch to Trakt history. Trakt refresh tokens work only once."""
    body = _history_body(media)
    refresh = _token(prefs, "trakt")
    if not (body and refresh):
        return False
    reply = api_request(
        "TRAKT",
        "POST",
        f"{trakt.TRAKT_API_BASE_URL}/oauth/token",
        params={
            "client_id": settings.TRAKT_API,
            "client_secret": settings.TRAKT_API_SECRET,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
    )
    prefs.tokens["trakt"] = helpers.encrypt(reply["refresh_token"])
    prefs.save(update_fields=["tokens"])
    api_request(
        "TRAKT",
        "POST",
        f"{trakt.TRAKT_API_BASE_URL}/sync/history",
        params=body,
        headers={
            "trakt-api-version": "2",
            "trakt-api-key": settings.TRAKT_API,
            "Authorization": f"Bearer {reply['access_token']}",
        },
    )
    return True


def to_simkl(prefs, media):
    """Add the watch to Simkl history."""
    body = _history_body(media)
    token = _token(prefs, "simkl")
    if not (body and token):
        return False
    api_request(
        "SIMKL",
        "POST",
        "https://api.simkl.com/sync/history",
        params=body,
        headers={
            "Authorization": f"Bearer {token}",
            "simkl-api-key": settings.SIMKL_ID,
        },
    )
    return True


def to_anilist(prefs, media):
    """Set status, progress and score of an anime (matched by MAL id) on AniList."""
    token = _token(prefs, "anilist")
    item = media.item
    if not token or item.source != Sources.MAL.value:
        return False
    headers = {"Authorization": f"Bearer {token}"}

    def graphql(query, variables):
        return api_request(
            "ANILIST",
            "POST",
            "https://graphql.anilist.co",
            params={"query": query, "variables": variables},
            headers=headers,
        )["data"]

    found = graphql(
        "query($mal:Int){Media(idMal:$mal,type:ANIME){id}}",
        {"mal": int(item.media_id)},
    )["Media"]
    values = {"id": found["id"], "progress": media.progress}
    if status := ANILIST_STATUS.get(media.status):
        values["status"] = status
    if media.score is not None:
        values["score"] = int(media.score * 10)
    graphql(
        "mutation($id:Int,$status:MediaListStatus,$progress:Int,$score:Int)"
        "{SaveMediaListEntry(mediaId:$id,status:$status,progress:$progress,"
        "scoreRaw:$score){id}}",
        values,
    )
    return True


def targets(prefs, kind):
    """Return the names of the chosen services that take this kind of media."""
    if kind == "anime":
        return ["anilist"] if prefs.anilist_push else []
    chosen = {
        "jellyfin": prefs.jellyfin_push,
        "trakt": prefs.trakt_push,
        "simkl": prefs.simkl_push,
    }
    return [name for name, on in chosen.items() if on]


@shared_task(name="Push watched state")
def push_watched(kind, pk):
    """Send one watch to each chosen service; one failure does not stop the rest."""
    model = {"movie": Movie, "episode": Episode, "anime": Anime}[kind]
    owner = "related_season__user" if kind == "episode" else "user"
    media = model.objects.filter(pk=pk).select_related("item", owner).first()
    if media is None:
        return None
    user = media.related_season.user if kind == "episode" else media.user
    prefs = SyncSettings.objects.filter(user=user).first()
    if prefs is None:
        return None
    done = []
    for name in targets(prefs, kind):
        try:
            sent = (
                to_jellyfin(user, media)
                if name == "jellyfin"
                else {"trakt": to_trakt, "simkl": to_simkl, "anilist": to_anilist}[
                    name
                ](prefs, media)
            )
        except Exception as error:  # noqa: BLE001
            # only the type: a message could carry the request, which holds tokens
            logger.warning("Push to %s failed: %s", name, type(error).__name__)
            continue
        if sent:
            done.append(name)
    return done
