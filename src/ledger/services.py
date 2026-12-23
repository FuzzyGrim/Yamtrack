"""Small write operations used by the views."""

from decimal import Decimal

from django.utils import timezone

from app import formatters
from ledger.models import Experience, Opinion

STEP = Decimal("0.5")


def parse_rating(raw, scale=formatters.FIVE, current=None):
    """Return a half-star rating from text typed on a scale, or None.

    current is the rating already stored, kept when the input is unchanged.
    """
    stored = None if current is None else current * 2
    score = formatters.typed_score(str(raw), scale, stored)
    if score is None:
        return None
    value = score / 2
    if value < STEP:
        return None
    return (value / STEP).to_integral_value() * STEP


def log_experience(user, work, when=None, rating=None, review="", *, spoiler=False):
    """Record one viewing, play or read, with an optional entry opinion.

    The standing opinion follows the latest rating unless it has been set by hand.
    """
    when = when or timezone.now()
    exp = Experience.objects.create(
        user=user, work=work, started_at=when, ended_at=when, source="manual"
    )
    if rating is not None or review:
        Opinion.objects.create(
            user=user,
            work=work,
            experience=exp,
            rating=rating,
            review_md=review,
            spoiler=spoiler,
        )
        if rating is not None:
            standing, created = Opinion.objects.get_or_create(
                user=user, work=work, experience=None, defaults={"rating": rating}
            )
            if not created and standing.follows_latest:
                standing.rating = rating
                standing.save(update_fields=["rating", "updated_at"])
    return exp


def set_standing(user, work, rating, review, *, spoiler=False):
    """Set the overall rating and review by hand (stops following the latest)."""
    return Opinion.objects.update_or_create(
        user=user,
        work=work,
        experience=None,
        defaults={
            "rating": rating,
            "review_md": review,
            "spoiler": spoiler,
            "follows_latest": False,
        },
    )[0]
