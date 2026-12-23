"""What next: things you want, planned or own and have not started."""

import re

from django.core.cache import cache

from app import formatters
from catalog.models import Kind, Work
from ledger import insight
from ledger.models import Experience, Fit, Progress
from ownership.models import Entitlement, Possession
from social import wants

TOP = 30
MINUTES_PER_PAGE = 1.5
# value -> (label, lowest minutes, highest minutes)
LENGTHS = {
    "short": ("Under 3 hours", 1, 180),
    "medium": ("3 to 15 hours", 181, 900),
    "long": ("Over 15 hours", 901, 10**9),
}


def minutes_of(work, fit=None):
    """Return how long a work takes: your own figure, else what is known of it."""
    if fit and fit.minutes:
        return fit.minutes
    for name in ("visual_novel", "boardgame"):
        detail = getattr(work, name, None)
        if detail and detail.minutes:
            return detail.minutes
    book = getattr(work, "book", None)
    if book and book.pages:
        return int(book.pages * MINUTES_PER_PAGE)
    return _film_runtime(work)


def _film_runtime(work):
    """Read a film's runtime from already cached metadata; never fetches."""
    # ponytail: cache only, so a cold film has no length until its page is opened.
    item = work.item
    if not item or item.source != "tmdb" or item.media_type != "movie":
        return None
    data = cache.get(f"tmdb_movie_{item.media_id}") or {}
    runtime = data.get("details", {}).get("runtime") or ""
    found = re.fullmatch(r"(?:(\d+)h )?(\d+)m", runtime)
    return int(found[1] or 0) * 60 + int(found[2]) if found else None


def _candidates(user, *, owned_only):
    """Return (wanted, planned, owned, unstarted pool) work ids."""
    wanted = set(wants.wanted(user).values_list("work_id", flat=True))
    planned = set(
        Progress.objects.filter(
            user=user, status__in=wants.LEGACY_STATUSES
        ).values_list("work_id", flat=True)
    )
    owned = set(
        Entitlement.objects.filter(user=user, hidden=False).values_list(
            "work_id", flat=True
        )
    ) | set(
        Possession.objects.filter(user=user, disposed_on__isnull=True).values_list(
            "work_id", flat=True
        )
    )
    started = set(
        Progress.objects.filter(user=user)
        .exclude(status__in=wants.LEGACY_STATUSES)
        .values_list("work_id", flat=True)
    ) | set(
        Experience.objects.filter(user=user, revoked_at=None).values_list(
            "work_id", flat=True
        )
    )
    pool = (wanted | planned | owned) - started
    if owned_only:
        pool &= owned
    return wanted, planned, owned, pool


def _fits_filter(minutes, fit, mood, length):
    """Return whether a work passes the mood and length choices."""
    if mood and mood not in (fit.moods if fit else []):
        return False
    if length not in LENGTHS:
        return True
    _, low, high = LENGTHS[length]
    return minutes is not None and low <= minutes <= high


def what_next(user, kind="", *, owned_only=False, mood="", length=""):
    """Rank unstarted works by how you rate their medium and facets.

    mood and length narrow the list to works you (or their details) marked so.

    No streaks or nagging: a wanted work sorts above a merely owned one.
    """
    wanted, planned, owned, pool = _candidates(user, owned_only=owned_only)
    works = Work.objects.filter(pk__in=pool).select_related(
        "item", "book", "boardgame", "visual_novel"
    )
    if kind in Kind.values:
        works = works.filter(kind=kind)
    fits = {f.work_id: f for f in Fit.objects.filter(user=user, work__in=pool)}
    averages = {
        group["name"]: {row["label"]: row["average"] for row in group["rows"]}
        for group in insight.taste(user)
    }
    rows = []
    for work in works:
        fit = fits.get(work.pk)
        minutes = minutes_of(work, fit)
        if not _fits_filter(minutes, fit, mood, length):
            continue
        label = work.get_kind_display()
        scores = [averages.get("Facets", {}).get(str(f)) for f in work.facets or []] + [
            averages.get("Media", {}).get(label)
        ]
        scores = [s for s in scores if s is not None]
        why = []
        if work.pk in wanted:
            why.append("on your wants")
        elif work.pk in planned:
            why.append("planned")
        if work.pk in owned:
            why.append("owned")
        if minutes:
            why.append(f"about {max(1, round(minutes / 60))} h")
        if fit and fit.moods:
            why.append(", ".join(fit.moods))
        score = sum(scores) / len(scores) if scores else 0
        if scores:
            # stored ratings are half-stars; show them on the user's scale
            shown = formatters.labelled(round(score * 2, 1), user.rating_scale)
            why.append(f"you rate this kind {shown}")
        rows.append((work.pk in wanted, score, work, ", ".join(why)))
    rows.sort(key=lambda r: (-r[0], -r[1], r[2].title))
    return [{"work": work, "why": why} for _, _, work, why in rows[:TOP]]
