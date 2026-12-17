"""Refresh the metadata of items from their providers.

Used by the web views and by the REST API.
"""

import logging

from django.conf import settings
from django.core.cache import cache

from app.models import Item, MediaTypes, Sources
from app.providers import services, tmdb

logger = logging.getLogger(__name__)

# Seconds after the metadata was fetched during which it can't be synced again
SYNC_COOLDOWN = 3


class SyncError(Exception):
    """The metadata of an item can't be synced."""


class ManualSyncError(SyncError):
    """Manual items don't have a provider to sync from."""


class RecentlySyncedError(SyncError):
    """The metadata was fetched less than SYNC_COOLDOWN seconds ago."""

    def __init__(self, retry_after):
        """Store the seconds to wait before syncing again."""
        self.retry_after = retry_after
        super().__init__(f"Synced recently, retry after {retry_after} seconds.")


def get_cache_key(media_type, media_id, source, season_number=None):
    """Return the cache key of the provider metadata of an item."""
    cache_key = f"{source}_{media_type}_{media_id}"
    if media_type == MediaTypes.SEASON.value:
        cache_key += f"_{season_number}"
    return cache_key


def sync_metadata(media_type, media_id, source, season_number=None):
    """Fetch the metadata of an item again, and update the item with it.

    The episode items of a season are updated too, and the releases of the item
    are fetched again. Return the updated item.

    Raise ManualSyncError for manual items, and RecentlySyncedError if the
    metadata was fetched less than SYNC_COOLDOWN seconds ago.
    """
    if source == Sources.MANUAL.value:
        raise ManualSyncError

    cache_key = get_cache_key(media_type, media_id, source, season_number)
    ttl = cache.ttl(cache_key)
    logger.debug("%s - Cache TTL for: %s", cache_key, ttl)
    # The metadata is cached for CACHE_TIMEOUT seconds, and its ttl counts down
    if ttl is not None and ttl > (settings.CACHE_TIMEOUT - SYNC_COOLDOWN):
        raise RecentlySyncedError(
            max(1, ttl - (settings.CACHE_TIMEOUT - SYNC_COOLDOWN)),
        )

    deleted = cache.delete(cache_key)
    logger.debug("%s - Old cache deleted: %s", cache_key, deleted)

    metadata = services.get_media_metadata(
        media_type,
        media_id,
        source,
        [season_number],
    )
    item, _created = Item.objects.update_or_create(
        media_id=media_id,
        source=source,
        media_type=media_type,
        season_number=season_number,
        defaults={
            "title": metadata["title"],
            "image": metadata["image"],
        },
    )

    if media_type == MediaTypes.SEASON.value:
        _sync_episode_items(item, metadata)

    item.fetch_releases(delay=False)
    return item


def _sync_episode_items(season_item, metadata):
    """Update the title and image of the episode items of a season."""
    episodes = tmdb.process_episodes(metadata, {})
    existing_episodes = {
        episode.episode_number: episode
        for episode in Item.objects.filter(
            source=season_item.source,
            media_type=MediaTypes.EPISODE.value,
            media_id=season_item.media_id,
            season_number=season_item.season_number,
        )
    }

    episodes_to_update = []
    for episode_data in episodes:
        episode_item = existing_episodes.get(episode_data["episode_number"])
        if episode_item is not None:
            episode_item.title = metadata["title"]
            episode_item.image = episode_data["image"]
            episodes_to_update.append(episode_item)

    logger.info(
        "Found %s existing episodes to update for %s",
        len(episodes_to_update),
        season_item,
    )
    if episodes_to_update:
        updated_count = Item.objects.bulk_update(
            episodes_to_update,
            ["title", "image"],
            batch_size=100,
        )
        logger.info(
            "Successfully updated %s episodes for %s",
            updated_count,
            season_item,
        )
