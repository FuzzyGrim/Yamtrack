"""The other things you did, as journal entries: logs, comments, plans, bulk edits.

The tracker history and the listens have their own readers; app.activity merges all.
"""

from django.urls import reverse

from ledger import richtext
from ledger.models import Experience, Plan
from social.models import Comment, PlanItem

LIMIT = 200  # ponytail: newest 200 of each kind per window, paginate if it bites
WORDS = 280


def _window(queryset, field, since, until):
    if since is not None:
        queryset = queryset.filter(**{f"{field}__gte": since})
    if until is not None:
        queryset = queryset.filter(**{f"{field}__lt": until})
    return queryset.order_by(f"-{field}")[:LIMIT]


def _entry(key, when, title, text, url, words=""):
    return {
        "id": key,
        "date": when,
        "media_type": "event",
        "item": None,
        "changes": [],
        "accent": "default",
        "kind": "activity",
        "event": {
            "title": title,
            "text": text,
            "url": url,
            "words": richtext.close(words[:WORDS]),
        },
    }


def entries(user, since=None, until=None):
    """Return the ledger events of one user in [since, until)."""
    out = []
    # the backfill's own rows mirror tracker history, which is already listed
    logs = Experience.objects.filter(
        user=user, revoked_at__isnull=True, work__isnull=False
    ).exclude(source__in=["yamtrack", "takeout"])
    for exp in _window(logs.select_related("work"), "ended_at", since, until):
        words = next((o.review_md for o in exp.opinions.all() if o.review_md), "")
        out.append(
            _entry(
                f"log-{exp.pk}",
                exp.ended_at,
                exp.work.title,
                "Watched together" if exp.source == "plan" else "Logged",
                reverse("ml_work", args=[exp.work_id]),
                words,
            )
        )
    comments = Comment.objects.filter(author=user).select_related("work")
    out.extend(
        _entry(
            f"comment-{c.pk}",
            c.created_at,
            c.work.title,
            "Commented",
            reverse("ml_work", args=[c.work_id]),
            "" if c.spoiler else c.body,
        )
        for c in _window(comments, "created_at", since, until)
    )
    wanted = PlanItem.objects.filter(added_by=user).select_related("work", "plan")
    for item in _window(wanted, "created_at", since, until):
        where = "your wants" if item.plan.personal else item.plan.title
        out.append(
            _entry(
                f"plan-{item.pk}",
                item.created_at,
                item.work.title,
                f"Planned, on {where}",
                reverse("ml_work", args=[item.work_id]),
                item.note,
            )
        )
    bulk = Plan.objects.filter(user=user, state=Plan.State.APPLIED)
    out.extend(
        _entry(
            f"bulk-{plan.pk}",
            plan.changed_at,
            "Bulk edit",
            f"{len(plan.changes)} changes",
            reverse("ml_bulk"),
        )
        for plan in _window(bulk, "changed_at", since, until)
    )
    return out
