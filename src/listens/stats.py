"""Numbers about listening, computed from the ledger."""

from datetime import datetime, timedelta

from django.db.models import Count, Max, Min, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from listens.models import Listen

PERIODS = {"week": 7, "month": 30, "year": 365}


def listens(user, start=None, end=None):
    """Return the user's live listens in an optional half-open range."""
    qs = Listen.objects.filter(user=user, deleted_at=None)
    if start:
        qs = qs.filter(listened_at__gte=start)
    if end:
        qs = qs.filter(listened_at__lt=end)
    return qs


def since_period(period):
    """Return the start of a named period (week, month, year), or None for all time."""
    days = PERIODS.get(period)
    return timezone.now() - timedelta(days=days) if days else None


def hours(qs):
    """Return hours heard: measured play time, else the track length."""
    total = qs.aggregate(ms=Sum(Coalesce("played_ms", "track_ms", 0)))["ms"] or 0
    return round(total / 3_600_000, 1)


def top_artists(qs, n=10):
    """Return [{artist, n}] by listen count."""
    return list(
        qs.values("artist").annotate(n=Count("id")).order_by("-n", "artist")[:n]
    )


def top_tracks(qs, n=10):
    """Return [{artist, track, n}] grouped by the cross-source name key."""
    rows = (
        qs.values("name_key")
        .annotate(n=Count("id"), artist=Max("artist"), track=Max("track"))
        .order_by("-n", "track")[:n]
    )
    return [{"artist": r["artist"], "track": r["track"], "n": r["n"]} for r in rows]


def top_releases(qs, n=10):
    """Return [{release, artist, n}] for listens that have a release name."""
    rows = (
        qs.exclude(release="")
        .values("release")
        .annotate(n=Count("id"), artist=Max("artist"))
        .order_by("-n", "release")[:n]
    )
    return list(rows)


def per_month(qs):
    """Return [{month, n}] oldest first."""
    rows = (
        qs.annotate(month=TruncMonth("listened_at"))
        .values("month")
        .annotate(n=Count("id"))
        .order_by("month")
    )
    return list(rows)


def year_range(year):
    """Return (start, end) UTC datetimes for a calendar year."""
    tz = timezone.get_current_timezone()
    return (
        datetime(year, 1, 1, tzinfo=tz),
        datetime(year + 1, 1, 1, tzinfo=tz),
    )


def span(qs):
    """Return the first and last listen times."""
    return qs.aggregate(first=Min("listened_at"), last=Max("listened_at"))
