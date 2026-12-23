"""Copy Yamtrack's personal rows into the ledger (strangler step, idempotent)."""

from decimal import ROUND_HALF_UP, Decimal

from app.models import (
    TV,
    Anime,
    BoardGame,
    Book,
    Comic,
    Episode,
    Game,
    Manga,
    Movie,
    Season,
)
from catalog import backfill as catalog_backfill
from ledger.models import Experience, Opinion, Progress

TOP_MODELS = [TV, Anime, Manga, Movie, Game, Book, Comic, BoardGame]


def rating_from_score(score):
    """Map a 0 to 10 score to half-stars (0.5 to 5), or None when unrated."""
    if not score:
        return None
    half = (Decimal(score) / 2 * 2).quantize(Decimal(1), rounding=ROUND_HALF_UP) / 2
    return max(Decimal("0.5"), min(Decimal(5), half))


def _standing(user, subject_kwargs, media):
    rating = rating_from_score(media.score)
    if rating is None and not media.notes:
        return 0
    Opinion.objects.update_or_create(
        user=user,
        experience=None,
        **subject_kwargs,
        defaults={"rating": rating, "review_md": media.notes},
    )
    return 1


def _experience(user, subject_kwargs, ref, started, ended):
    exp, created = Experience.objects.get_or_create(
        user=user,
        source="yamtrack",
        source_ref=ref,
        defaults={"started_at": started, "ended_at": ended, **subject_kwargs},
    )
    return exp, created


def _follow(user, ref, started, ended):
    """Keep a copied experience on the dates the tracker entry has now."""
    Experience.objects.filter(user=user, source="yamtrack", source_ref=ref).update(
        started_at=started, ended_at=ended
    )


def run():
    """Fill Progress, Opinion and Experience from Yamtrack rows. Returns counts."""
    counts = {"progress": 0, "opinion": 0, "experience": 0}
    counts["catalog"] = catalog_backfill.run()
    for model in TOP_MODELS:
        for media in model.objects.select_related("item", "item__work", "user"):
            work = media.item.work
            Progress.objects.update_or_create(
                user=media.user,
                work=work,
                mode="default",
                defaults={"status": media.status, "amount": media.progress},
            )
            counts["progress"] += 1
            counts["opinion"] += _standing(media.user, {"work": work}, media)
            ref = f"{model.__name__}:{media.pk}"
            _follow(media.user, ref, media.start_date, media.end_date)
            if media.status == "Completed" and media.end_date:
                _, created = _experience(
                    media.user,
                    {"work": work},
                    ref,
                    media.start_date,
                    media.end_date,
                )
                counts["experience"] += created
    for season in Season.objects.select_related("item", "item__edition", "user"):
        edition = getattr(season.item, "edition", None)
        if edition is not None:
            counts["opinion"] += _standing(season.user, {"edition": edition}, season)
    for ep in Episode.objects.select_related(
        "item", "item__part", "related_season__user"
    ):
        part = getattr(ep.item, "part", None)
        _follow(ep.related_season.user, f"Episode:{ep.pk}", None, ep.end_date)
        if part is None or not ep.end_date:
            continue
        exp, created = _experience(
            ep.related_season.user,
            {"part": part},
            f"Episode:{ep.pk}",
            None,
            ep.end_date,
        )
        counts["experience"] += created
        if ep.notes:
            Opinion.objects.get_or_create(
                user=ep.related_season.user,
                part=part,
                experience=exp,
                defaults={"review_md": ep.notes},
            )
    return counts
