"""A user's own wants: what they intend to do, owned or not, for any medium.

A want is a plan item on the user's personal plan. It is not a status: the list
pages hold what you do or did, the library holds what you have, wants hold what
you mean to get to.
"""

from django.apps import apps
from django.db import transaction

from app.mixins import disable_fetch_releases
from catalog.models import Work
from ledger.models import Progress
from social.models import PlanItem, SharedPlan

TITLE = "Wants"
LEGACY_STATUSES = ("Planning", "Backlog", "Wishlist")
PRIORITIES = {0: "", 1: "low", 2: "medium", 3: "high"}


def wants_plan(user):
    """Return the user's personal plan, creating it on first use."""
    plan = SharedPlan.objects.filter(owner=user, personal=True).first()
    if plan is None:
        plan = SharedPlan.objects.create(owner=user, title=TITLE, personal=True)
    return plan


def wanted(user):
    """Return the user's open wants."""
    return PlanItem.objects.filter(
        plan__owner=user, plan__personal=True, done=False
    ).select_related("work", "work__item")


def is_wanted(user, work):
    """Return True when the work is an open want."""
    return wanted(user).filter(work=work).exists()


def add_want(user, work, note="", priority=0, planned_for=None):
    """Put a work on the wants. Returns (item, created); repeating is safe."""
    priority = priority if priority in PRIORITIES else 0
    item, made = PlanItem.objects.get_or_create(
        plan=wants_plan(user),
        work=work,
        defaults={
            "added_by": user,
            "note": note[:200],
            "priority": priority,
            "planned_for": planned_for,
        },
    )
    if not made and item.done:
        item.done = False
        item.save(update_fields=["done"])
    return item, made


def remove_want(user, work):
    """Drop a want. Returns how many rows went."""
    gone, _ = PlanItem.objects.filter(
        plan__owner=user, plan__personal=True, work=work
    ).delete()
    return gone


def start(user, work):
    """Turn a want into doing it: the want closes and the work is In progress."""
    with transaction.atomic():
        PlanItem.objects.filter(
            plan__owner=user, plan__personal=True, work=work
        ).update(done=True)
        progress, made = Progress.objects.get_or_create(
            user=user, work=work, mode="default", defaults={"status": "In progress"}
        )
        if not made and progress.status in LEGACY_STATUSES:
            progress.status = "In progress"
            progress.save()
        item = work.item
        if item is not None:
            model = apps.get_model("app", item.media_type.replace("_", "").capitalize())
            with disable_fetch_releases():
                rows = list(model.objects.filter(item=item, user=user))
                if not rows:
                    model.objects.create(item=item, user=user, status="In progress")
                for row in rows:
                    if row.status in LEGACY_STATUSES:
                        row.status = "In progress"
                        row.save()


def _legacy_models():
    """Return the list models that carry a status."""
    names = ("Movie", "TV", "Anime", "Manga", "Game", "Book", "Comic", "BoardGame")
    return [apps.get_model("app", name) for name in names]


def legacy_rows():
    """Return list rows that are really wants (Planning, Backlog, Wishlist)."""
    return [
        (model, model.objects.filter(status__in=LEGACY_STATUSES))
        for model in _legacy_models()
    ]


def convert_legacy(*, apply=False):
    """Move Planning, Backlog and Wishlist list rows to wants. Returns counts."""
    from catalog.backfill import _work_for  # noqa: PLC0415

    counts = {}
    for model, rows in legacy_rows():
        counts[model.__name__] = rows.count()
        if not apply:
            continue
        for row in rows.select_related("item", "user"):
            work = Work.objects.filter(item=row.item).first() or _work_for(row.item)
            if work is None:
                continue
            add_want(row.user, work)
            Progress.objects.filter(
                user=row.user, work=work, status__in=LEGACY_STATUSES
            ).delete()
            row.delete()
    return counts
