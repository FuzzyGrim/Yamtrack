"""Start tracking media from their providers.

Used by the web views and by the REST API.
"""

import logging

from app.models import Item, MediaTypes, Season, Status
from app.providers import services

logger = logging.getLogger(__name__)


def get_or_create_item(media_type, media_id, source, season_number=None):
    """Return the item of a media from a provider, created if it doesn't exist.

    The metadata is fetched even if the item exists, so a ProviderAPIError is
    raised if the provider doesn't have the media.
    """
    metadata = services.get_media_metadata(
        media_type,
        media_id,
        source,
        [season_number],
    )
    item, _created = Item.objects.get_or_create(
        media_id=media_id,
        source=source,
        media_type=media_type,
        season_number=season_number,
        defaults={
            "title": metadata["title"],
            "image": metadata["image"],
        },
    )
    return item


def watch_episode(
    user,
    media_id,
    source,
    season_number,
    episode_number,
    *,
    end_date=None,
    notes="",
):
    """Add a watch of an episode of a TV show season, and return the season.

    If the user doesn't track the season yet, it's tracked as in progress.
    """
    try:
        season = Season.objects.get(
            item__media_id=media_id,
            item__source=source,
            item__season_number=season_number,
            item__episode_number=None,
            user=user,
        )
    except Season.DoesNotExist:
        tv_with_seasons_metadata = services.get_media_metadata(
            "tv_with_seasons",
            media_id,
            source,
            [season_number],
        )
        season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]

        item, _created = Item.objects.get_or_create(
            media_id=media_id,
            source=source,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
            defaults={
                "title": tv_with_seasons_metadata["title"],
                "image": season_metadata["image"],
            },
        )
        season = Season.objects.create(
            item=item,
            user=user,
            score=None,
            status=Status.IN_PROGRESS.value,
            notes="",
        )
        logger.info("%s did not exist, it was created successfully.", season)

    season.watch(episode_number, end_date, notes)
    return season
