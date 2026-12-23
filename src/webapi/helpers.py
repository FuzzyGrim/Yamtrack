"""Shared pieces for the web API: errors, the user's listens, times and streaks."""

from datetime import timedelta

from django.http import JsonResponse

from listens.models import Listen


def error(status, message):
    """Return a JSON error body with the given status."""
    return JsonResponse({"error": message}, status=status)


def user_listens(user):
    """Return the user's live listens. Callers slice or aggregate; never iterate all."""
    return Listen.objects.filter(user=user, deleted_at=None)


def rfc3339(value):
    """Return a datetime the way Go writes it (second precision, Z for UTC)."""
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def longest_streak(days):
    """Return the longest run of consecutive dates in a sorted list."""
    best = run = 0
    prev = None
    for day in days:
        run = run + 1 if prev is not None and day - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = day
    return best


def current_streak(days, today):
    """Return the run of active days ending today (or yesterday) in a date list."""
    found = set(days)
    day = today if today in found else today - timedelta(days=1)
    count = 0
    while day in found:
        count += 1
        day -= timedelta(days=1)
    return count
