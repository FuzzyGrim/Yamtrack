import logging

from django.contrib.auth import get_user_model
from django.utils import translation
from django.utils.translation import gettext as _

import events
from app.mixins import disable_fetch_releases
from app.models import MediaTypes
from app.templatetags import app_tags
from config.jobs import shared_task
from integrations import importrun
from integrations.imports import (
    anilist,
    goodreads,
    helpers,
    hltb,
    imdb,
    jellyfin,
    kitsu,
    letterboxd,
    mal,
    simkl,
    steam,
    storygraph,
    trakt,
    yamtrack,
)

logger = logging.getLogger(__name__)
ERROR_TITLE = "\n\n\n Couldn't import the following media: \n\n"


def format_media_type_display(count, media_type):
    """Format media type display with proper pluralization."""
    if count == 0:
        return None
    if count == 1:
        return f"{count} {dict(MediaTypes.choices).get(media_type, media_type)}"
    return f"{count} {app_tags.media_type_readable_plural(media_type)}"


def format_import_message(imported_counts, warning_messages=None):
    """Format the import result message based on counts and warnings."""
    parts = [
        format_media_type_display(count, media_type)
        for media_type, count in imported_counts.items()
    ]
    parts = [p for p in parts if p is not None]

    if not parts:
        info_message = _("No media was imported.")
    else:
        info_message = _("Imported %(media_list)s.") % {
            "media_list": helpers.join_with_commas_and(parts)
        }

    if warning_messages:
        return f"{info_message} {ERROR_TITLE} {warning_messages}"
    return info_message


def import_media(
    importer_func,
    identifier,
    user_id,
    mode,
    oauth_username=None,
    **kwargs,
):
    """Handle the import process for different media services."""
    user = get_user_model().objects.get(id=user_id)
    mode, _sep, flag = mode.partition(":")
    preview = flag == "preview"
    source = importer_func.__module__.rsplit(".", 1)[-1]

    # Celery tasks run outside a request, so build the warnings, errors and
    # summary in the user's language instead of LANGUAGE_CODE
    with translation.override(user.language):
        with disable_fetch_releases():
            if oauth_username is not None:
                kwargs["username"] = oauth_username
            imported_counts, warnings, _run = importrun.run(
                user,
                source,
                mode,
                preview,
                lambda: importer_func(identifier, user, mode, **kwargs),
            )

        if preview:
            return (
                _("Preview, nothing was saved.")
                + " "
                + format_import_message(imported_counts, warnings)
            )

        events.tasks.reload_calendar.delay()

        return format_import_message(imported_counts, warnings)


@shared_task(name="Import from Trakt")
def import_trakt(
    user_id, mode, token=None, file=None, username=None, redirect_uri=None
):
    """Celery task for importing media data from Trakt.

    Can import using OAuth (token provided), public username, or the contents of
    an export archive downloaded from the Trakt website.
    """
    return import_media(
        trakt.importer,
        token,
        user_id,
        mode,
        username,
        redirect_uri=redirect_uri,
        file=file,
    )


@shared_task(name="Import from SIMKL")
def import_simkl(token, user_id, mode, username=None):  # noqa: ARG001
    """Celery task for importing media data from SIMKL."""
    return import_media(simkl.importer, token, user_id, mode)


@shared_task(name="Import from MyAnimeList")
def import_mal(username, user_id, mode):
    """Celery task for importing anime and manga data from MyAnimeList."""
    return import_media(mal.importer, username, user_id, mode)


@shared_task(name="Import from AniList")
def import_anilist(user_id, mode, token=None, username=None):
    """Celery task for importing media data from AniList."""
    return import_media(anilist.importer, token, user_id, mode, username)


@shared_task(name="Import from Kitsu")
def import_kitsu(username, user_id, mode):
    """Celery task for importing anime and manga data from Kitsu."""
    return import_media(kitsu.importer, username, user_id, mode)


@shared_task(name="Import from Yamtrack")
def import_yamtrack(file, user_id, mode):
    """Celery task for importing media data from Yamtrack."""
    return import_media(yamtrack.importer, file, user_id, mode)


@shared_task(name="Import from HowLongToBeat")
def import_hltb(file, user_id, mode):
    """Celery task for importing media data from HowLongToBeat."""
    return import_media(hltb.importer, file, user_id, mode)


@shared_task(name="Import from Jellyfin")
def import_jellyfin(user_id, mode):
    """Celery task for importing the watch history of the tied Jellyfin account."""
    return import_media(jellyfin.importer, "", user_id, mode)


@shared_task(name="Import from Steam")
def import_steam(username, user_id, mode):
    """Celery task for importing game data from Steam."""
    return import_media(steam.importer, username, user_id, mode)


@shared_task(name="Import from IMDB")
def import_imdb(file, user_id, mode):
    """Celery task for importing media data from IMDB."""
    return import_media(imdb.importer, file, user_id, mode)


@shared_task(name="Import from GoodReads")
def import_goodreads(file, user_id, mode):
    """Celery task for importing media data from GoodReads."""
    return import_media(goodreads.importer, file, user_id, mode)


@shared_task(name="Import from Letterboxd")
def import_letterboxd(file, user_id, mode):
    """Celery task for importing a Letterboxd diary."""
    return import_media(letterboxd.importer, file, user_id, mode)


@shared_task(name="Import from StoryGraph")
def import_storygraph(file, user_id, mode):
    """Celery task for importing a StoryGraph export."""
    return import_media(storygraph.importer, file, user_id, mode)
