"""Mirror what is on a Jellyfin server as Availability rows (never ownership)."""

import logging

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from catalog.models import ExternalId
from ownership.models import Availability

logger = logging.getLogger(__name__)

SYSTEM = "jellyfin"
NAMESPACE = {"Movie": "tmdb:movie", "Series": "tmdb:tv"}


def fetch_items():
    """Return Jellyfin movies and series with their provider ids."""
    response = requests.get(
        f"{settings.JELLYFIN_URL.rstrip('/')}/Items",
        params={
            "Recursive": "true",
            "IncludeItemTypes": "Movie,Series",
            "Fields": "ProviderIds",
        },
        headers={"X-Emby-Token": settings.JELLYFIN_API_KEY},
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


def mirror(items=None, user=None):
    """Upsert Availability for matched items and drop rows no longer on the server."""
    items = fetch_items() if items is None else items
    user = user or target_user()
    if user is None:
        return {"matched": 0, "unmatched": 0, "removed": 0}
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
            system=SYSTEM,
            system_item_id=item["Id"],
            defaults={"work": ext.work, "last_seen": started},
        )
        matched += 1
    removed = Availability.objects.filter(
        user=user, system=SYSTEM, last_seen__lt=started
    ).delete()[0]
    logger.info("Jellyfin mirror: %s matched, %s unmatched", matched, unmatched)
    return {"matched": matched, "unmatched": unmatched, "removed": removed}
