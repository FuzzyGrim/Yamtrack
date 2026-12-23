"""Import the watch history of a Jellyfin account (movies and episodes)."""

import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _

from app.models import Anime, Episode, MediaTypes, Movie, Sources, Status
from app.providers.services import ProviderAPIError
from integrations.imports.helpers import MediaImportError
from integrations.models import Removed
from integrations.webhooks import anime_mappings
from integrations.webhooks.jellyfin import JellyfinWebhookProcessor

logger = logging.getLogger(__name__)

PAGE = 500
UNMAPPED = "unmapped"
SHOWN_LOST = 10  # titles named in the import note
TIMEOUT = 30


def jellyfin_name(user):
    """Return the Jellyfin account name tied to this user in ML_JELLYFIN_USERS."""
    for pair in settings.ML_JELLYFIN_USERS.split(","):
        server, _sep, mine = pair.partition(":")
        if server.strip() and mine.strip().lower() == user.username.lower():
            return server.strip()
    return ""


def _get(path, **params):
    url = settings.JELLYFIN_URL.rstrip("/") + path
    headers = {"Authorization": f'MediaBrowser Token="{settings.JELLYFIN_NOW_KEY}"'}
    try:
        response = requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as error:
        msg = _("Could not reach Jellyfin")
        raise MediaImportError(msg) from error
    return response.json()


def _played(jf_user):
    """Yield every played movie and episode of one Jellyfin account."""
    start = 0
    while True:
        data = _get(
            f"/Users/{jf_user}/Items",
            Recursive="true",
            Filters="IsPlayed",
            IncludeItemTypes="Movie,Episode",
            Fields="ProviderIds",
            EnableUserData="true",
            StartIndex=start,
            Limit=PAGE,
        )
        items = data.get("Items", [])
        yield from items
        start += PAGE
        if not items or start >= data.get("TotalRecordCount", 0):
            return


def _series_ids(jf_user):
    """Map Jellyfin series id to its provider ids."""
    data = _get(
        f"/Users/{jf_user}/Items",
        Recursive="true",
        IncludeItemTypes="Series",
        Fields="ProviderIds",
    )
    return {s["Id"]: s.get("ProviderIds", {}) for s in data.get("Items", [])}


def _when(item):
    return parse_datetime((item.get("UserData") or {}).get("LastPlayedDate") or "")


def importer(_identifier, user, _mode, recent_days=None):
    """Import played movies and episodes; what is already tracked stays as it is.

    recent_days limits the run to items played that recently (the periodic job).
    """
    if not (settings.JELLYFIN_URL and settings.JELLYFIN_NOW_KEY):
        msg = _("Jellyfin is not configured on this server")
        raise MediaImportError(msg)
    name = jellyfin_name(user)
    if not name:
        msg = _("No Jellyfin account is tied to your user (ML_JELLYFIN_USERS)")
        raise MediaImportError(msg)
    accounts = {a["Name"].lower(): a["Id"] for a in _get("/Users")}
    jf_user = accounts.get(name.lower())
    if not jf_user:
        msg = _("Jellyfin has no account named %(name)s") % {"name": name}
        raise MediaImportError(msg)

    series = _series_ids(jf_user)
    processor = JellyfinWebhookProcessor()
    counts = {MediaTypes.MOVIE.value: 0, MediaTypes.TV.value: 0}
    skipped = 0
    failed = 0
    lost = []  # titles no tracker entry could be found for
    started = timezone.now()
    cutoff = started - timedelta(days=recent_days) if recent_days else None
    for item in _played(jf_user):
        when = _when(item)
        if cutoff and (not when or when < cutoff):
            continue
        try:
            result = _import_item(item, user, series, processor)
        except ProviderAPIError:  # one episode TMDB cannot find must not stop the rest
            logger.warning("Jellyfin import: no TMDB data for %s", item.get("Name"))
            lost.append(_label(item))
            failed += 1
            continue
        if result == UNMAPPED:
            lost.append(_label(item))
            skipped += 1
        elif result is None:
            skipped += 1
        else:
            counts[result] += 1
    _drop_rewatch_copies(user, started)
    logger.info(
        "Jellyfin import for %s: %s, skipped %s, failed %s",
        user.username,
        counts,
        skipped,
        failed,
    )
    note = _("%(n)s already tracked, without a TMDB id or not found were skipped") % {
        "n": skipped + failed
    }
    if lost:
        note += " " + _("Could not place: %(titles)s") % {
            "titles": ", ".join(lost[:SHOWN_LOST])
            + (" ..." if len(lost) > SHOWN_LOST else "")
        }
    return {k: v for k, v in counts.items() if v}, note if skipped + failed else ""


def _label(item):
    """Name an item the way a person would look for it."""
    if item.get("Type") != "Episode":
        return item.get("Name") or "?"
    return "{} S{:02}E{:02}".format(
        item.get("SeriesName") or "?",
        item.get("ParentIndexNumber") or 0,
        item.get("IndexNumber") or 0,
    )


def _drop_rewatch_copies(user, since):
    """Remove anime copies this run created for shows that were already tracked.

    The webhook path starts a new rewatch entry when the old one is completed;
    an import of past plays must never do that.
    """
    for fresh in Anime.objects.filter(user=user, created_at__gte=since):
        older = Anime.objects.filter(
            user=user, item=fresh.item, created_at__lt=since
        ).exists()
        twin = (
            Anime.objects.filter(user=user, item=fresh.item, created_at__gte=since)
            .exclude(pk=fresh.pk)
            .filter(pk__lt=fresh.pk)
            .exists()
        )
        if older or twin:
            fresh.delete()


def _anime_place(user, item, series):
    """Return (MAL id, episode) for an episode of an anime show, else None.

    The id is empty for an episode MAL does not know, which would otherwise fall
    through to a TV Show copy of the anime.
    """
    tvdb = series.get(item.get("SeriesId"), {}).get("Tvdb")
    if not (user.anime_enabled and tvdb):
        return None
    mapping = anime_mappings.fetch_mapping_data()
    if not any(key.startswith(f"tvdb_show:{tvdb}:") for key in mapping):
        return None
    return anime_mappings.get_mal_id_from_tvdb(
        mapping, tvdb, item.get("ParentIndexNumber"), item.get("IndexNumber")
    )


def _is_anime_special(user, item, series):
    """Tell whether this is a season 0 special that MAL lists as its own entry.

    "Mark the series as played" in Jellyfin also marks these, which would turn
    every film and OVA of the franchise into Completed. They are skipped.
    """
    tvdb = series.get(item.get("SeriesId"), {}).get("Tvdb")
    if item.get("ParentIndexNumber") != 0 or not (user.anime_enabled and tvdb):
        return False
    mapping = anime_mappings.fetch_mapping_data()
    mal_id, _episode = anime_mappings.get_mal_id_from_tvdb(
        mapping, tvdb, 0, item.get("IndexNumber")
    )
    return bool(mal_id)


def _removed_since(user, item, series, when):
    """Tell whether you deleted this title after Jellyfin last saw it played.

    What you do by hand wins: only a play newer than the removal brings it back.
    """
    removed = Removed.objects.filter(user=user)
    if when:
        removed = removed.filter(removed_at__gte=when)
    if item.get("Type") == "Movie":
        tmdb = item.get("ProviderIds", {}).get("Tmdb")
        return removed.filter(
            item__source=Sources.TMDB.value,
            item__media_type=MediaTypes.MOVIE.value,
            item__media_id=tmdb,
        ).exists()
    ids = series.get(item.get("SeriesId"), {})
    season, number = item.get("ParentIndexNumber"), item.get("IndexNumber")
    match = Q(
        item__source=Sources.TMDB.value,
        item__media_id=ids.get("Tmdb"),
    ) & (
        Q(item__media_type=MediaTypes.TV.value)
        | Q(item__media_type=MediaTypes.SEASON.value, item__season_number=season)
        | Q(
            item__media_type=MediaTypes.EPISODE.value,
            item__season_number=season,
            item__episode_number=number,
        )
    )
    if user.anime_enabled and ids.get("Tvdb"):
        mapping = anime_mappings.fetch_mapping_data()
        mal_id, _episode = anime_mappings.get_mal_id_from_tvdb(
            mapping, ids["Tvdb"], season, number
        )
        if mal_id:
            match |= Q(item__source=Sources.MAL.value, item__media_id=mal_id)
    return removed.filter(match).exists()


def _import_item(item, user, series, processor):  # noqa: PLR0911
    """Import one played item; return its media type, or None when skipped."""
    when = _when(item)
    ids = item.get("ProviderIds", {})
    payload = {
        "Event": "MarkPlayed",
        "Item": {**item, "UserData": {"Played": True}},
        "Series": {"ProviderIds": series.get(item.get("SeriesId"), {})},
    }
    tmdb = ids.get("Tmdb")
    if _removed_since(user, item, series, when):
        return None
    processor.watched_at = when  # date what it creates by the play, not by the sync
    if item.get("Type") == "Movie":
        if (
            not tmdb
            or Movie.objects.filter(
                user=user, item__source=Sources.TMDB.value, item__media_id=tmdb
            ).exists()
        ):
            return None
        processor._process_media(
            payload,
            user,
            {"tmdb_id": tmdb, "imdb_id": ids.get("Imdb"), "tvdb_id": None},
        )
        movie = Movie.objects.filter(user=user, item__media_id=tmdb).first()
        if movie and when and movie.status == Status.COMPLETED.value:
            movie.end_date = when
            movie.save()
        return MediaTypes.MOVIE.value
    show = series.get(item.get("SeriesId"), {}).get("Tmdb")
    if _is_anime_special(user, item, series):
        return None
    anime = _anime_place(user, item, series)
    if anime and not anime[0]:
        return UNMAPPED
    if (
        not show
        or Episode.objects.filter(
            related_season__user=user,
            item__media_id=show,
            item__season_number=item.get("ParentIndexNumber"),
            item__episode_number=item.get("IndexNumber"),
        ).exists()
    ):
        return None
    before = timezone.now()
    if anime and not (ids.get("Tvdb") or ids.get("AniDb")):
        # without its own ids the episode would be filed as a TV show
        processor._handle_anime(anime[0], anime[1], payload, user)
    else:
        processor._process_media(
            payload,
            user,
            processor._extract_external_ids(payload),
        )
    episode = (
        Episode.objects.filter(
            related_season__user=user,
            item__media_id=show,
            item__season_number=item.get("ParentIndexNumber"),
            item__episode_number=item.get("IndexNumber"),
        )
        .order_by("-created_at")
        .first()
    )
    if episode and when:
        episode.end_date = when
        episode.save()
    changed = Anime.history.filter(history_date__gte=before).exists()
    return MediaTypes.TV.value if episode or changed else None
