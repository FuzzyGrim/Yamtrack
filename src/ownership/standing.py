"""Where an item stands for a user: engagement, plan, and what is held.

One place computes it, so every page says the same thing. Library means what you
hold now: active store entitlements and copies not yet disposed of. A server only
makes something available; it is not ownership.
"""

from django.apps import apps

from catalog.models import Work
from ledger.models import Progress
from ownership.models import Availability, Entitlement, Possession


def held_by_work(user, work_ids):
    """Return {work_id: [labels]} for what the user holds now."""
    out = {}
    entitlements = Entitlement.objects.filter(
        user=user, work_id__in=work_ids, status=Entitlement.Status.ACTIVE
    )
    for row in entitlements:
        out.setdefault(row.work_id, []).append(row.store)
    copies = Possession.objects.filter(
        user=user, work_id__in=work_ids, disposed_on__isnull=True
    )
    for row in copies:
        out.setdefault(row.work_id, []).append(row.form)
    return out


def held_by_item(user, item_ids):
    """Return {item_id: [labels]} for list entries, by their catalog item."""
    works = dict(Work.objects.filter(item_id__in=item_ids).values_list("id", "item_id"))
    held = held_by_work(user, list(works))
    return {works[work_id]: sorted(set(labels)) for work_id, labels in held.items()}


def available_by_work(user, work_ids):
    """Return {work_id: [systems]} for what a media server has."""
    out = {}
    rows = Availability.objects.filter(user=user, work_id__in=work_ids)
    for row in rows:
        out.setdefault(row.work_id, []).append(row.system)
    return out


def library_work_ids(user):
    """Return ids of works the user holds now (the Library)."""
    entitled = Entitlement.objects.filter(
        user=user, status=Entitlement.Status.ACTIVE
    ).values_list("work_id", flat=True)
    copies = Possession.objects.filter(user=user, disposed_on__isnull=True).values_list(
        "work_id", flat=True
    )
    return set(entitled) | set(copies)


def engagement(user, work):
    """Return the user's list status for a work, or None when not on a list."""
    row = Progress.objects.filter(user=user, work=work, mode="default").first()
    if row:
        return row.status
    item = work.item
    if item is None:
        return None
    model = apps.get_model("app", item.media_type.replace("_", "").capitalize())
    legacy = model.objects.filter(item=item, user=user).first()
    return legacy.status if legacy else None


def standing(user, work):
    """Return {engagement, planned, held, available} for one work."""
    from social.wants import is_wanted  # noqa: PLC0415  (avoids an import cycle)

    return {
        "engagement": engagement(user, work),
        "planned": is_wanted(user, work),
        "held": held_by_work(user, [work.id]).get(work.id, []),
        "available": available_by_work(user, [work.id]).get(work.id, []),
    }
