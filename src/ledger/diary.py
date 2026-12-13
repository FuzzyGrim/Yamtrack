"""Build the diary feed with a fixed number of queries."""

import itertools

from django.db.models import Min

from ledger.models import Experience, Opinion


def work_of(exp):
    """Return the work an experience belongs to, through part or edition."""
    return exp.work or (exp.part and exp.part.work) or exp.edition.work


def _month(entry):
    return (entry["exp"].ended_at or entry["exp"].created_at).strftime("%B %Y")


def entries(user, kind="", year=""):
    """Return the newest 500 diary entries for a user."""
    rows = (
        Experience.objects.filter(user=user, revoked_at__isnull=True)
        .select_related("work", "part__work", "edition__work")
        .prefetch_related("opinions")
    )
    if year.isdigit():
        rows = rows.filter(ended_at__year=int(year))
    standing = {
        o.work_id: o.rating
        for o in Opinion.objects.filter(user=user, experience=None, work__isnull=False)
    }
    first_seen = dict(
        Experience.objects.filter(
            user=user, revoked_at__isnull=True, work__isnull=False
        )
        .values("work")
        .annotate(first=Min("ended_at"))
        .values_list("work", "first")
    )
    result = []
    for exp in rows.order_by("-ended_at", "-created_at")[:500]:
        work = work_of(exp)
        if kind and work.kind != kind:
            continue
        opinions = list(exp.opinions.all())
        entry = opinions[0] if opinions else None
        first = first_seen.get(exp.work_id)
        result.append(
            {
                "exp": exp,
                "work": work,
                "rating": (entry and entry.rating) or standing.get(work.id),
                "review": entry.review_md[:200] if entry else "",
                "spoiler": bool(entry and entry.spoiler),
                "rewatch": bool(first and exp.ended_at and first < exp.ended_at),
            }
        )
    return result


def by_month(items):
    """Group entries (already newest first) by month label."""
    return [(m, list(g)) for m, g in itertools.groupby(items, key=_month)]
