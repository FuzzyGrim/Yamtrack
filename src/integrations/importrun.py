"""Run an importer while noting what it did: preview, report and undo."""

import json
import re
from contextlib import nullcontext

from django.apps import apps
from django.core import serializers
from django.db import transaction
from django.utils import timezone

from integrations.models import ImportRun, Removed

# parents first: undo restores in this order and deletes in the reverse one
MODELS = (
    "tv",
    "season",
    "episode",
    "movie",
    "anime",
    "manga",
    "game",
    "book",
    "comic",
    "boardgame",
)
KEEP = 20  # runs kept per user
UNSURE = re.compile(r"same .{0,12}ID|multiple|more than one|matched to", re.IGNORECASE)


class _RollbackError(Exception):
    """Raised on purpose to throw a dry run away."""


def live(model_name, user):
    """Return one media model's rows for a user."""
    model = apps.get_model("app", model_name)
    owner = "related_season__user" if model_name == "episode" else "user"
    return model.objects.filter(**{owner: user}).select_related("item")


def snapshot(user):
    """Return {(model, pk): (serialized row, title)} for all of a user's media."""
    rows = {}
    for name in MODELS:
        objs = list(live(name, user))
        for obj, row in zip(
            objs, json.loads(serializers.serialize("json", objs)), strict=True
        ):
            title = obj.item.title
            if name == "episode":
                number = obj.item.episode_number or 0
                title += f" S{obj.item.season_number or 0:02}E{number:02}"
            rows[name, obj.pk] = (row, title)
    return rows


def _record(meta, warnings, old, new):
    user, source, mode, dry_run = meta
    created = [[m, pk, new[m, pk][1]] for m, pk in new if (m, pk) not in old]
    touched = [
        key
        for key, (row, _title) in old.items()
        if key not in new or new[key][0]["fields"] != row["fields"]
    ]
    changed = [[m, pk, old[m, pk][1]] for m, pk in touched]
    if not (dry_run or created or changed or warnings):
        return None
    run = ImportRun.objects.create(
        user=user,
        source=source,
        mode=mode,
        dry_run=dry_run,
        warnings=warnings or "",
        created=created,
        changed=changed,
        before=[] if dry_run else [old[key][0] for key in touched],
        after={}
        if dry_run
        else {
            f"{m}:{pk}": new[m, pk][0]["fields"] for m, pk in touched if (m, pk) in new
        },
    )
    keep = ImportRun.objects.filter(user=user).values_list("pk", flat=True)[:KEEP]
    ImportRun.objects.filter(user=user).exclude(pk__in=list(keep)).delete()
    return run


def run(user, source, mode, dry_run, do_import):
    """Call do_import() and record the difference. A dry run saves nothing.

    ponytail: a dry run holds one transaction for the whole import, so on SQLite
    other writes wait; split the provider look-ups out if that ever hurts.
    """
    old = snapshot(user)
    result = new = None
    try:
        with transaction.atomic() if dry_run else nullcontext():
            result = do_import()
            new = snapshot(user)
            if dry_run:
                raise _RollbackError  # noqa: TRY301
    except _RollbackError:
        pass
    counts, warnings = result
    record = _record((user, source, mode, dry_run), warnings, old, new)
    return counts, warnings, record


def undo(record):
    """Put the library back as it was before this import.

    Rows the import added are removed. Rows it changed or deleted are restored,
    unless you edited them again since; returns how many were left alone.
    """
    if record.dry_run or record.undone_at:
        return 0
    kept = 0
    started = timezone.now()
    with transaction.atomic():
        for name in reversed(MODELS):
            pks = [pk for m, pk, _title in record.created if m == name]
            if pks:
                live(name, record.user).filter(pk__in=pks).delete()
        rows = sorted(
            record.before, key=lambda r: MODELS.index(r["model"].split(".")[1])
        )
        current = snapshot(record.user)
        restore = []
        for row in rows:
            name = row["model"].split(".")[1]
            now = current.get((name, row["pk"]))
            if now and now[0]["fields"] != record.after.get(f"{name}:{row['pk']}"):
                kept += 1
                continue
            restore.append(row)
        for obj in serializers.deserialize("json", json.dumps(restore)):
            obj.save()
        # undoing is not removing: the same import may be run again
        Removed.objects.filter(user=record.user, removed_at__gte=started).delete()
        record.undone_at = timezone.now()
        record.save(update_fields=["undone_at"])
    return kept


def lines(record):
    """Split the importer's warnings into (unsure, failed) lines with a search term."""
    unsure, failed = [], []
    for line in filter(None, (s.strip() for s in record.warnings.split("\n"))):
        if "title: " in line:
            term = line.rsplit("title: ", 1)[1]
        else:
            term = line.split(": ", 1)[0]
        (unsure if UNSURE.search(line) else failed).append((line, term[:80]))
    return unsure, failed
