"""Plan and apply bulk edits: preview first, then one transaction, then undo."""

import re
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.db import transaction

from catalog.backfill import work_for_item
from catalog.models import Work
from ledger.models import Opinion, Plan, Progress
from social import privacy
from social.models import EntryShare

TRACKED = ("tv", "anime", "manga", "movie", "game", "book", "comic", "boardgame")
LIMIT = 1000
CONFIRM_ABOVE = 100
TERM = re.compile(r"^(kind|status|title|rating|item|tag)(>=|<=|~|=)(.+)$")
FIELDS = ("status", "rating", "visibility", "tag")
AUDIENCES = ("private", "friends", "public")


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
        key, op, value = match.groups()
        if key == "status":
            value = value.replace("_", " ")
        terms.append((key, op, value))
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
        elif key == "item" and op == "=":
            ids = [int(i) for i in value.split(",") if i.isdigit()]
            rows = rows.filter(work__item_id__in=ids)
        elif key == "tag" and op == "=":
            rows = rows.filter(work_id__in=tagged(user, value.replace("_", " ")))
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


def tags_of(user, work_id):
    """Return the tags of the standing opinion on a work."""
    op = Opinion.objects.filter(user=user, work_id=work_id, experience=None).first()
    return list(op.tags) if op else []


def tagged(user, tag):
    """Return ids of the works this user gave a tag."""
    rows = Opinion.objects.filter(user=user, experience=None).exclude(tags=[])
    return [
        work_id for work_id, tags in rows.values_list("work_id", "tags") if tag in tags
    ]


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
        if key == "visibility" and value not in AUDIENCES:
            msg = f"Unknown audience: {value}"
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
    changes, seen = [], set()
    for row in rows:
        for field, value in assignments.items():
            # one change per work, however many modes it has
            key = (row.work_id, field, row.mode if field == "status" else "")
            if key in seen:
                continue
            seen.add(key)
            new = None if field == "visibility" and value == "private" else value
            old = _current(
                user, {"work_id": row.work_id, "field": field, "mode": row.mode}
            )
            if field == "tag":
                new = old if value in old else [*old, value]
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


def _tracker_rows(user, work_id):
    """Return the list rows (what the pages show) that mirror a work."""
    work = Work.objects.select_related("item").get(pk=work_id)
    if work.item_id is None:
        return None
    model = apps.get_model("app", work.item.media_type)
    return model.objects.filter(user=user, item_id=work.item_id)


def _write(user, change, value):
    if change["field"] == "visibility":
        work = Work.objects.get(pk=change["work_id"])
        audience, group = privacy.parse_choice(value or "")
        privacy.set_entry(user, work, privacy.ENTRY, audience, group)
        return
    if change["field"] == "tag":
        Opinion.objects.update_or_create(
            user=user,
            work_id=change["work_id"],
            experience=None,
            defaults={"tags": value},
        )
        return
    # update(), not save(): the plan itself is the one event of a bulk edit
    rows = _tracker_rows(user, change["work_id"])
    if change["field"] == "status":
        updated = Progress.objects.filter(
            user=user, work_id=change["work_id"], mode=change["mode"]
        ).first()
        updated.status = value
        updated.save()
        if rows is not None and change["mode"] == "default":
            rows.update(status=value)
    else:
        if rows is not None:
            rows.update(score=None if value is None else Decimal(value) * 2)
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
    if change["field"] == "visibility":
        share = EntryShare.objects.filter(
            user=user, work_id=change["work_id"], field=privacy.ENTRY
        ).first()
        if share is None:
            return None
        if share.audience == "group":
            return f"group:{share.group_id}"
        return share.audience
    if change["field"] == "status":
        row = Progress.objects.filter(
            user=user, work_id=change["work_id"], mode=change["mode"]
        ).first()
        return row.status if row else None
    if change["field"] == "tag":
        return tags_of(user, change["work_id"])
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


def sync(user, item_ids=None):
    """Give tracked titles of a user their ledger rows, so selectors see them."""
    for name in TRACKED:
        rows = apps.get_model("app", name).objects.filter(user=user)
        if item_ids is not None:
            rows = rows.filter(item_id__in=item_ids)
        for media in rows:
            work = Work.objects.filter(item_id=media.item_id).first()
            work = work or work_for_item(media.item)
            Progress.objects.update_or_create(
                user=user,
                work=work,
                mode="default",
                defaults={"status": media.status, "amount": media.progress},
            )


def kinds():
    """Kind values for the contract."""
    return sorted(Work.objects.values_list("kind", flat=True).distinct())
