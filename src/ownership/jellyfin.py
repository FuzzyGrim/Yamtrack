"""Mirror what is on a Jellyfin server as Availability rows (never ownership)."""

import logging

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from app import providers
from app.mixins import disable_fetch_releases
from app.models import TV, Item, Movie, Sources, Status
from catalog.models import ExternalId
from integrations.models import Removed
from ownership.models import Availability

logger = logging.getLogger(__name__)

SYSTEM = "jellyfin"
NAMESPACE = {"Movie": "tmdb:movie", "Series": "tmdb:tv"}
LIST_TYPES = {"Movie": ("movie", Movie), "Series": ("tv", TV)}
NEW_TITLES_PER_RUN = 100  # provider look-ups per run, to stay polite


def fetch_items():
    """Return Jellyfin movies and series with their provider ids."""
    response = requests.get(
        f"{settings.JELLYFIN_URL.rstrip('/')}/Items",
        params={
            "Recursive": "true",
            "IncludeItemTypes": "Movie,Series",
            "Fields": "ProviderIds",
        },
        headers={"Authorization": f'MediaBrowser Token="{settings.JELLYFIN_API_KEY}"'},
        timeout=settings.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json().get("Items", [])


def target_user():
    """Return the user whose server this is (single-user first)."""
    users = get_user_model().objects
    if settings.ML_JELLYFIN_USER:
        return users.get(username=settings.ML_JELLYFIN_USER)
    return users.order_by("id").first()


def list_available(user, items, get_metadata=None):
    """Put server titles you do not track on your lists as Available.

    "Available, not planned": on the server, but no intent to watch. Titles you
    already track keep whatever status they have. Never Planning, never owned.
    Returns how many entries were created.
    """
    get_metadata = get_metadata or providers.services.get_media_metadata
    made = looked_up = 0
    for entry in items:
        kind = LIST_TYPES.get(entry.get("Type"))
        tmdb = str((entry.get("ProviderIds") or {}).get("Tmdb") or "")
        if not kind or not tmdb:
            continue
        media_type, model = kind
        item = Item.objects.filter(
            media_id=tmdb, source=Sources.TMDB.value, media_type=media_type
        ).first()
        if item is None:
            if looked_up >= NEW_TITLES_PER_RUN:
                continue
            looked_up += 1
            try:
                meta = get_metadata(media_type, tmdb, Sources.TMDB.value)
            except Exception:
                logger.exception("Jellyfin title %s could not be looked up", tmdb)
                continue
            with disable_fetch_releases():
                item = Item.objects.create(
                    media_id=tmdb,
                    source=Sources.TMDB.value,
                    media_type=media_type,
                    title=meta["title"],
                    image=meta.get("image") or settings.IMG_NONE,
                )
        if (
            model.objects.filter(item=item, user=user).exists()
            or Removed.objects.filter(item=item, user=user).exists()
        ):
            continue
        with disable_fetch_releases():
            model.objects.create(item=item, user=user, status=Status.AVAILABLE.value)
        made += 1
    return made


def mirror(items=None, user=None, *, lists=None, get_metadata=None, system=SYSTEM):
    """Upsert Availability for matched items and drop rows no longer on the server.

    Plex and Emby reuse this with their items in the same shape.
    """
    items = fetch_items() if items is None else items
    user = user or target_user()
    if user is None:
        return {"matched": 0, "unmatched": 0, "removed": 0, "listed": 0}
    started = timezone.now()
    matched = unmatched = 0
    for item in items:
        namespace = NAMESPACE.get(item.get("Type"))
        tmdb = (item.get("ProviderIds") or {}).get("Tmdb")
        ext = (
            ExternalId.objects.filter(namespace=namespace, value=str(tmdb))
            .select_related("work")
            .first()
            if namespace and tmdb
            else None
        )
        if ext is None:
            unmatched += 1
            continue
        Availability.objects.update_or_create(
            user=user,
            system=system,
            system_item_id=item["Id"],
            defaults={"work": ext.work, "last_seen": started},
        )
        matched += 1
    removed = Availability.objects.filter(
        user=user, system=system, last_seen__lt=started
    ).delete()[0]
    logger.info("%s mirror: %s matched, %s unmatched", system, matched, unmatched)
    lists = settings.ML_JELLYFIN_LISTS if lists is None else lists
    listed = list_available(user, items, get_metadata) if lists else 0
    return {
        "matched": matched,
        "unmatched": unmatched,
        "removed": removed,
        "listed": listed,
    }
