"""Diary and reviews: commentary first, poster second (Letterboxd style)."""

from collections import OrderedDict

from django.db.models import Count

from catalog.models import Kind
from ledger.models import Experience, Opinion, Progress
from relations.models import Relation

PAGE = 60


def statuses(user, work_ids):
    """Map work id to the user's status for it (the most recently updated row)."""
    rows = Progress.objects.filter(user=user, work__in=work_ids).order_by("updated_at")
    return {p.work_id: p.status for p in rows}


def reviews(user, status="", limit=PAGE):
    """Return the user's written reviews, newest first, each with its status."""
    rows = list(
        Opinion.objects.filter(user=user, work__isnull=False)
        .exclude(review_md="")
        .select_related("work", "experience")
        .order_by("-updated_at")
    )
    mine = statuses(user, [o.work_id for o in rows])
    for row in rows:
        row.status = mine.get(row.work_id, "")
    return [r for r in rows if not status or r.status == status][:limit]


def diary(user, limit=PAGE * 2):
    """Return watched, played and read entries grouped by month, newest first."""
    rows = list(
        Experience.objects.filter(
            user=user,
            revoked_at__isnull=True,
            work__isnull=False,
            ended_at__isnull=False,  # a dated entry is something finished
        )
        .select_related("work")
        .order_by("-ended_at", "-created_at")[:limit]
    )
    entry_opinions = {
        o.experience_id: o
        for o in Opinion.objects.filter(user=user, experience__in=[r.id for r in rows])
    }
    standing = {
        o.work_id: o
        for o in Opinion.objects.filter(
            user=user, experience=None, work__in=[r.work_id for r in rows if r.work_id]
        )
    }
    months = OrderedDict()
    for row in rows:
        when = row.ended_at or row.created_at
        key = when.strftime("%B %Y")
        opinion = entry_opinions.get(row.id) or standing.get(row.work_id)
        months.setdefault(key, []).append(
            {"exp": row, "when": when, "opinion": opinion}
        )
    return months


def podcasts(user):
    """Return the user's podcasts with status and how often each was logged."""
    rows = list(
        Progress.objects.filter(user=user, work__kind=Kind.PODCAST)
        .select_related("work")
        .order_by("work__title")
    )
    logged = dict(
        Experience.objects.filter(user=user, work__kind=Kind.PODCAST)
        .values_list("work_id")
        .annotate(n=Count("id"))
        .order_by()
    )
    for row in rows:
        row.logs = logged.get(row.work_id, 0)
    return rows


def videos(user):
    """Return the user's videos with status and channel name, by channel."""
    rows = list(
        Progress.objects.filter(user=user, work__kind=Kind.VIDEO)
        .select_related("work")
        .order_by("work__title")
    )
    channels, playlists = {}, {}
    for r in Relation.objects.filter(
        type="contains", to_work__in=[p.work_id for p in rows]
    ).select_related("from_work"):
        is_list = "playlist" in (r.from_work.facets or [])
        (playlists if is_list else channels)[r.to_work_id] = r.from_work.title
    for row in rows:
        row.channel = channels.get(row.work_id, "")
        row.playlist = playlists.get(row.work_id, "")
    return sorted(rows, key=lambda r: (r.channel, r.work.title))
