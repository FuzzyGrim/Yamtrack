"""Tell anime shows from films and specials, for the Anime list filter."""

import logging

from app.models import Item, MediaTypes, Sources

logger = logging.getLogger(__name__)

KINDS = [("show", "Shows"), ("movie", "Movies"), ("season", "Seasons")]


def kind(media_format):
    """Return show or movie. Specials and OVAs sit under their show (AnimeLink)."""
    value = (media_format or "").strip().lower()
    return "movie" if value == "movie" else "show"


def kind_q(wanted):
    """Return a Q that selects anime of one kind through their item."""
    from django.db.models import Q  # noqa: PLC0415

    from app.models import AnimeLink  # noqa: PLC0415

    if wanted == "season":
        # every season entry, the first one of each show included
        links = AnimeLink.objects.filter(kind=AnimeLink.Kind.SEASON)
        return Q(item_id__in=links.values("child_id")) | Q(
            item_id__in=links.values("parent_id")
        )
    movies = Q(item__format__iexact="Movie")
    return movies if wanted == "movie" else ~movies


def fill(limit=None):
    """Store the MAL format of anime items that lack one; return how many got it."""
    from app import providers  # noqa: PLC0415

    todo = Item.objects.filter(
        media_type=MediaTypes.ANIME.value, source=Sources.MAL.value, format=""
    )
    done = 0
    for item in todo[:limit]:
        try:
            meta = providers.services.get_media_metadata("anime", item.media_id, "mal")
        except Exception:  # noqa: BLE001
            logger.warning("No MAL format for %s", item.title)  # keep going
            continue
        found = (meta.get("details") or {}).get("format")
        if found:
            item.format = found
            item.save(update_fields=["format"])
            done += 1
    return done
