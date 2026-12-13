"""Small write operations used by the views."""

from decimal import Decimal, InvalidOperation

from django.utils import timezone

from ledger.models import Experience, Opinion

STEP = Decimal("0.5")


def parse_rating(raw):
    """Return a half-star rating from form text, or None when blank or invalid."""
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite() or value < STEP or value > Decimal(5):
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
