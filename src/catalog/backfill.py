"""Build catalog rows from Yamtrack's Item table (strangler step, idempotent)."""

import logging

import requests
from django.db.models import Q

from app.models import Item, MediaTypes
from app.providers import services
from catalog.models import ComicDetail, Edition, ExternalId, Kind, Part, Work

logger = logging.getLogger(__name__)

NAMESPACE = {
    ("tmdb", MediaTypes.MOVIE): "tmdb:movie",
    ("tmdb", MediaTypes.TV): "tmdb:tv",
    ("tmdb", MediaTypes.SEASON): "tmdb:tv",
    ("tmdb", MediaTypes.EPISODE): "tmdb:tv",
    ("mal", MediaTypes.ANIME): "mal:anime",
    ("mal", MediaTypes.MANGA): "mal:manga",
    ("anilist", MediaTypes.ANIME): "anilist:anime",
    ("anilist", MediaTypes.MANGA): "anilist:manga",
    ("igdb", MediaTypes.GAME): "igdb:game",
    ("openlibrary", MediaTypes.BOOK): "openlibrary:work",
    ("hardcover", MediaTypes.BOOK): "hardcover:book",
    ("comicvine", MediaTypes.COMIC): "comicvine:volume",
    ("bgg", MediaTypes.BOARDGAME): "bgg:boardgame",
}

# media type -> (kind, facets)
KIND = {
    MediaTypes.MOVIE: (Kind.MOVIE, []),
    MediaTypes.TV: (Kind.SHOW, []),
    MediaTypes.ANIME: (Kind.SHOW, ["anime"]),
    MediaTypes.GAME: (Kind.GAME, []),
    MediaTypes.BOARDGAME: (Kind.GAME, ["boardgame"]),
    MediaTypes.BOOK: (Kind.BOOK, []),
    MediaTypes.COMIC: (Kind.COMIC, []),
    MediaTypes.MANGA: (Kind.COMIC, ["manga"]),
}


def namespace_for(item):
    """Return the ExternalId namespace for an Item."""
    return NAMESPACE.get(
        (item.source, item.media_type),
        f"{item.source}:{item.media_type}",
    )


def _work_for(item):
    kind, facets = KIND[item.media_type]
    work = Work.objects.filter(item=item).first()
    if work is None:
        work = Work.objects.create(
            kind=kind,
            title=item.title,
            facets=facets,
            image=item.image if item.image.startswith("http") else "",
            item=item,
        )
        ExternalId.objects.get_or_create(
            namespace=namespace_for(item),
            value=item.media_id,
            defaults={"work": work},
        )
    return work


work_for_item = _work_for


def set_origins():
    """Fill the origin of MAL manga that have none, from MAL's own type.

    Without it a manhwa or manhua sits under Manga. A set origin is never changed,
    and a failed lookup is retried on the next run.
    """
    filled = 0
    items = Item.objects.filter(
        source="mal", media_type=MediaTypes.MANGA, work__isnull=False
    ).filter(Q(work__comic__isnull=True) | Q(work__comic__origin=""))
    for item in items:
        try:
            meta = services.get_media_metadata(
                MediaTypes.MANGA.value, item.media_id, item.source
            )
        except (services.ProviderAPIError, requests.RequestException):
            logger.warning("No origin yet for MAL manga %s", item.media_id)
            continue
        fmt = str(meta.get("details", {}).get("format", "")).lower()
        origin = fmt if fmt in ("manhwa", "manhua") else "manga"
        ComicDetail.objects.update_or_create(
            work=item.work, defaults={"origin": origin}
        )
        filled += 1
    return filled


def run():
    """Create Work, Edition and Part rows for every Item. Returns counts."""
    counts = {"work": 0, "edition": 0, "part": 0}
    top = Item.objects.exclude(
        media_type__in=[MediaTypes.SEASON, MediaTypes.EPISODE],
    )
    for item in top:
        if not hasattr(item, "work"):
            _work_for(item)
            counts["work"] += 1

    def show_work(item):
        parent = Item.objects.filter(
            source=item.source,
            media_id=item.media_id,
            media_type=MediaTypes.TV,
        ).first()
        return _work_for(parent) if parent else None

    for item in Item.objects.filter(media_type=MediaTypes.SEASON):
        work = show_work(item)
        if work and not hasattr(item, "edition"):
            Edition.objects.create(
                work=work,
                number=item.season_number,
                title=item.title,
                item=item,
            )
            counts["edition"] += 1
    for item in Item.objects.filter(media_type=MediaTypes.EPISODE):
        work = show_work(item)
        if work and not hasattr(item, "part"):
            edition = Edition.objects.filter(
                work=work,
                number=item.season_number,
            ).first()
            Part.objects.create(
                work=work,
                edition=edition,
                number=item.episode_number,
                title=item.title,
                item=item,
            )
            counts["part"] += 1
    if filled := set_origins():
        counts["origin"] = filled
    return counts
