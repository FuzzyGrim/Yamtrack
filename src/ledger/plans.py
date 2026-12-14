"""Plan and apply bulk edits: preview first, then one transaction, then undo."""

import re
from decimal import Decimal, InvalidOperation

from django.db import transaction

from catalog.models import Work
from ledger.models import Opinion, Plan, Progress

LIMIT = 1000
CONFIRM_ABOVE = 100
TERM = re.compile(r"^(kind|status|title|rating)(>=|<=|~|=)(.+)$")
FIELDS = ("status", "rating")


class PlanError(Exception):
    """A plan problem with an exit code (10 invalid, 6 conflict, 8 needs confirm)."""

    def __init__(self, message, code=10):
        """Keep the message and the CLI exit code."""
        super().__init__(message)
        self.code = code


def parse_selector(text):
    """Turn 'kind=game status=Planning' into a list of (key, op, value)."""
    terms = []
    for raw in text.split():
        match = TERM.match(raw)
        if not match:
            msg = f"Bad selector term: {raw}"
            raise PlanError(msg)
        terms.append(match.groups())
    return terms


def _rating(user, work_id):
    op = Opinion.objects.filter(user=user, work_id=work_id, experience=None).first()
    return op.rating if op else None


def select(user, text):
    """Return Progress rows (with works) matching the selector."""
    rows = Progress.objects.filter(user=user).select_related("work")
    after = []
    for key, op, value in parse_selector(text):
        if key == "kind" and op == "=":
            rows = rows.filter(work__kind=value)
        elif key == "status" and op == "=":
            rows = rows.filter(status=value)
        elif key == "title" and op in ("~", "="):
            rows = rows.filter(work__title__icontains=value)
        elif key == "rating" and op in (">=", "<=", "="):
            try:
                after.append((op, Decimal(value)))
            except InvalidOperation as e:
                msg = f"Bad rating: {value}"
                raise PlanError(msg) from e
        else:
            msg = f"Unsupported selector: {key}{op}"
            raise PlanError(msg)
    rows = list(rows.order_by("work__title", "id"))
    for op, number in after:
        rows = [r for r in rows if _ok(_rating(user, r.work_id), op, number)]
    return rows


def _ok(have, op, number):
    if have is None:
        return False
    return {">=": have >= number, "<=": have <= number, "=": have == number}[op]


def parse_assignments(items):
    """Turn ['status=Backlog'] into a dict, rejecting unknown fields and values."""
    out = {}
    for item in items:
        key, _, value = item.partition("=")
        if key not in FIELDS or not value:
            msg = f"Cannot set: {item}"
            raise PlanError(msg)
        if key == "status" and value not in Progress.Status.values:
            msg = f"Unknown status: {value}"
            raise PlanError(msg)
        out[key] = value
    if not out:
        msg = "Nothing to set"
        raise PlanError(msg)
    return out


def make_plan(user, selector, assignments):
    """Store a plan listing every change it would make. Writes nothing else."""
    rows = select(user, selector)
    if len(rows) > LIMIT:
        msg = f"{len(rows)} rows exceed the batch limit of {LIMIT}"
        raise PlanError(msg)
    changes = []
    for row in rows:
        for field, new in assignments.items():
            old = row.status if field == "status" else _rating(user, row.work_id)
            old = None if old is None else str(old)
            if old != new:
                changes.append(
                    {
                        "work_id": row.work_id,
                        "title": row.work.title,
                        "mode": row.mode,
                        "field": field,
                        "old": old,
                        "new": new,
                    }
                )
    return Plan.objects.create(
        user=user, selector=selector, assignments=assignments, changes=changes
    )


def _write(user, change, value):
    if change["field"] == "status":
        updated = Progress.objects.filter(
            user=user, work_id=change["work_id"], mode=change["mode"]
        ).first()
        updated.status = value
        updated.save()
    else:
        Opinion.objects.update_or_create(
            user=user,
            work_id=change["work_id"],
            experience=None,
            defaults={
                "rating": None if value is None else Decimal(value),
                "follows_latest": False,
            },
        )


def _current(user, change):
    if change["field"] == "status":
        row = Progress.objects.filter(
            user=user, work_id=change["work_id"], mode=change["mode"]
        ).first()
        return row.status if row else None
    rating = _rating(user, change["work_id"])
    return None if rating is None else str(rating)


def _run(plan, forward):
    want, after = ("old", "new") if forward else ("new", "old")
    with transaction.atomic():
        for change in plan.changes:
            if _current(plan.user, change) != change[want]:
                msg = f"{change['title']} changed since the plan was made"
                raise PlanError(msg, 6)
            _write(plan.user, change, change[after])


def apply_plan(plan, *, confirmed=False):
    """Apply a planned plan in one transaction."""
    if plan.state != Plan.State.PLANNED:
        msg = f"Plan is {plan.state}"
        raise PlanError(msg, 6)
    if len(plan.changes) > CONFIRM_ABOVE and not confirmed:
        msg = f"{len(plan.changes)} changes need --yes"
        raise PlanError(msg, 8)
    _run(plan, forward=True)
    plan.state = Plan.State.APPLIED
    plan.save()
    return plan


def undo_plan(plan):
    """Put every changed value back, if nothing moved since."""
    if plan.state != Plan.State.APPLIED:
        msg = f"Plan is {plan.state}"
        raise PlanError(msg, 6)
    _run(plan, forward=False)
    plan.state = Plan.State.UNDONE
    plan.save()
    return plan


def kinds():
    """Kind values for the contract."""
    return sorted(Work.objects.values_list("kind", flat=True).distinct())
