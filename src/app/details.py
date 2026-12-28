"""The user's tracking data shown with the provider metadata of a media.

Used by the detail pages and by the REST API.
"""

from collections import defaultdict

from app.helpers import refresh_item_image_if_missing
from app.models import BasicMedia


def get_user_medias(
    user,
    metadata,
    media_type,
    media_id,
    source,
    season_number=None,
):
    """Return the user's medias of a media from a provider.

    A missing image of the item is replaced with the image of the metadata.
    """
    user_medias = BasicMedia.objects.filter_media_prefetch(
        user,
        media_id,
        media_type,
        source,
        season_number=season_number,
    )
    if user_medias:
        refresh_item_image_if_missing(user_medias[0].item, metadata.get("image"))
    return user_medias


def get_tracked_episodes(
    user,
    media_id,
    source,
    season_number,
    episode_numbers=None,
):
    """Return the user's watches of the episodes of a season by episode number.

    The watches of each episode go from the latest to the first.
    """
    watches = BasicMedia.objects.get_season_episodes(
        user,
        media_id,
        source,
        season_number=season_number,
        episode_numbers=episode_numbers,
    )
    watches_by_number = defaultdict(list)
    for watch in watches:
        watches_by_number[watch.item.episode_number].append(watch)
    return dict(watches_by_number)
