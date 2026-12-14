"""Numbers about listening, computed from the ledger."""

from datetime import datetime, timedelta

from django.db.models import Count, Max, Min, Sum
from django.db.models.functions import Coalesce, TruncDate, TruncMonth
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


def summary(user, start=None, end=None, days=0):
    """Return listening numbers for a range, shown in Statistics and the Journal.

    start and end are datetimes or None (open). days > 0 adds the newest days
    that have listens, each with a count and its top artists.
    """
    qs = listens(user, start, end)
    out = {
        "listens": qs.count(),
        "hours": hours(qs),
        "artists": qs.values("artist").distinct().count(),
        "top_artists": top_artists(qs, 5),
        "top_tracks": top_tracks(qs, 5),
        "days": [],
    }
    if days and out["listens"]:
        rows = (
            qs.annotate(day=TruncDate("listened_at"))
            .values("day")
            .annotate(n=Count("id"))
            .order_by("-day")[:days]
        )
        for row in rows:
            day_qs = qs.annotate(day=TruncDate("listened_at")).filter(day=row["day"])
            names = [a["artist"] for a in top_artists(day_qs, 3)]
            out["days"].append({"day": row["day"], "n": row["n"], "artists": names})
    return out
