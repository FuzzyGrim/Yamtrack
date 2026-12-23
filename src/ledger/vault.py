"""A Markdown vault: one file per work, with version stamps for a safe round trip.

Every file carries `ml_id` (the work) and `ml_version` (the stamp of the stored
state when it was written). On import a file is applied only while the stored state
still has that stamp; a file written against older state is reported as a conflict
instead of overwriting newer changes (ADR-12: stamps, never file modification time).
"""

import hashlib
import json
import re
import zipfile
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.apps import apps
from django.utils import timezone

from catalog.models import Work
from ledger.jsonl_export import _each
from ledger.models import Opinion, Progress
from relations.models import Relation

FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)
LINKS = "\n## Links"
# the notes of the tracker entry, apart from the review above them
NOTES = "\n## Entry notes"
KEYS = (
    "title",
    "ml_id",
    "ml_version",
    "kind",
    "status",
    "rating",
    "spoiler",
    "tags",
    "notes_hash",
)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "untitled"


def _stamp(*rows):
    times = [x.updated_at for x in rows if x is not None]
    return int(max(times).timestamp() * 1_000_000) if times else 0


def _state(user, work_id):
    """Return the progress row, the standing opinion and the version stamp."""
    progress = Progress.objects.filter(user=user, work_id=work_id).first()
    opinion = Opinion.objects.filter(
        user=user, work_id=work_id, experience__isnull=True
    ).first()
    return progress, opinion, _stamp(progress, opinion)


def _entry(user, work):
    """Return the user's newest tracker entry for a work, or None."""
    item = work.item if work.item_id else None
    if item is None or item.media_type == "episode":
        return None
    model = apps.get_model("app", item.media_type)
    return model.objects.filter(user=user, item=item).order_by("-created_at").first()


def _hash(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()[:16]


def tracked_work_ids(user):
    """Ids of every work the user has progress or a standing opinion on."""
    ids = set(Progress.objects.filter(user=user).values_list("work_id", flat=True))
    ids |= set(
        Opinion.objects.filter(user=user, experience__isnull=True).values_list(
            "work_id", flat=True
        )
    )
    ids.discard(None)
    return sorted(ids)


def _preload(user, ids):
    """Load progress, standing opinions and accepted links for many works at once."""
    progress, opinions, links = {}, {}, {}
    for row in _each(
        Progress.objects.filter(user=user).order_by("id"), "work_id__in", ids
    ):
        progress.setdefault(row.work_id, row)
    standing = Opinion.objects.filter(user=user, experience__isnull=True)
    for row in _each(standing, "work_id__in", ids):
        opinions.setdefault(row.work_id, row)
    accepted = Relation.objects.filter(status="accepted").select_related("to_work")
    for r in _each(accepted, "from_work_id__in", ids):
        links.setdefault(r.from_work_id, []).append(
            f"- {r.type}: [[{r.to_work.title}]]"
        )
    return progress, opinions, links


def render(work, progress, opinion, links, notes=None):
    """Return (path, text) for one work; notes is None without a tracker entry."""
    stamp = _stamp(progress, opinion)
    ids = ", ".join(f"{e.namespace}:{e.value}" for e in work.external_ids.all())
    rating = opinion.rating if opinion and opinion.rating is not None else ""
    head = [
        "---",
        f"title: {json.dumps(work.title)}",
        f"datetime: {(timezone.now()).strftime('%Y-%m-%dT%H:%M:%S')}",
        f"description: {json.dumps(f'{work.kind} tracked in MediaLedger')}",
        f"tags: {json.dumps([work.kind])}",
        f"ml_id: {work.id}",
        f"ml_version: {stamp}",
        f"kind: {work.kind}",
        f"status: {json.dumps(progress.status if progress else '')}",
        f"rating: {rating}",
        f"spoiler: {str(bool(opinion and opinion.spoiler)).lower()}",
        f"ids: {json.dumps(ids)}",
        "---",
        "",
    ]
    if notes is not None:
        head.insert(-2, f"notes_hash: {_hash(notes)}")
    body = (opinion.review_md if opinion else "") or ""
    text = "\n".join(head) + body + "\n"
    if notes is not None and notes.strip():
        text += NOTES + "\n\n" + notes.strip() + "\n"
    if links:
        text += LINKS + "\n\n" + "\n".join(links) + "\n"
    return f"{work.kind}/{_slug(work.title)}-{work.id}.md", text


def export_vault(user):
    """Return zip bytes holding the whole vault plus an index.md."""
    buffer = BytesIO()
    index = ["# MediaLedger vault", ""]
    ids = tracked_work_ids(user)
    progress, opinions, links = _preload(user, ids)
    works = Work.objects.order_by("kind", "title").prefetch_related("external_ids")
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for work in _each(works, "id__in", ids):
            entry = _entry(user, work)
            path, text = render(
                work,
                progress.get(work.id),
                opinions.get(work.id),
                links.get(work.id, []),
                entry.notes if entry else None,
            )
            archive.writestr(path, text)
            index.append(f"- [[{work.title}]] ({work.kind})")
        archive.writestr("index.md", "\n".join(index) + "\n")
    return buffer.getvalue()


def _meta(raw):
    meta = {}
    for line in raw.splitlines():
        key, _, value = line.partition(": ")
        if key in KEYS:
            try:
                meta[key] = json.loads(value)
            except ValueError:
                meta[key] = value
    return meta


def import_vault(user, data):
    """Apply edited files. Returns counts of applied, unchanged and conflicts."""
    counts = {"applied": 0, "unchanged": 0, "conflicts": [], "skipped": 0}
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as e:
        msg = "Not a vault zip"
        raise ValueError(msg) from e
    with archive:
        for name in archive.namelist():
            match = FRONT.match(archive.read(name).decode())
            meta = _meta(match.group(1)) if match else {}
            if "ml_id" not in meta or "ml_version" not in meta:
                counts["skipped"] += 1
                continue
            body = match.group(2).split(LINKS)[0]
            review, _, notes = body.partition(NOTES)
            _apply(user, meta, review.strip("\n"), counts, name)
            if "notes_hash" in meta:
                _apply_notes(user, meta, notes.strip(), counts, name)
    return counts


def _apply_notes(user, meta, notes, counts, name):
    """Take edited notes back unless they changed here since the export."""
    work = Work.objects.filter(pk=meta["ml_id"]).select_related("item").first()
    entry = _entry(user, work) if work else None
    if entry is None or notes == entry.notes.strip():
        return
    stamp = str(meta["notes_hash"])
    # an untouched section must not undo a newer note
    if _hash(notes) == stamp:
        return
    if _hash(entry.notes) != stamp:
        counts["conflicts"].append(name)
        return
    entry.notes = notes
    entry.save(update_fields=["notes"])
    counts["notes"] = counts.get("notes", 0) + 1


def _apply(user, meta, body, counts, name):
    progress, opinion, stamp = _state(user, int(meta["ml_id"]))
    work = Work.objects.filter(pk=meta["ml_id"]).first()
    if work is None:
        counts["skipped"] += 1
        return
    try:
        rating = (
            Decimal(str(meta.get("rating", "")))
            if str(meta.get("rating", ""))
            else None
        )
    except InvalidOperation:
        rating = None
    same = (
        (progress.status if progress else "") == meta.get("status", "")
        and (opinion.rating if opinion else None) == rating
        and ((opinion.review_md if opinion else "") or "") == body
        and bool(opinion and opinion.spoiler) == (meta.get("spoiler") in (True, "true"))
    )
    if same:
        counts["unchanged"] += 1
    elif int(meta["ml_version"]) != stamp:
        counts["conflicts"].append(name)
    else:
        status = meta.get("status", "")
        if status in Progress.Status.values:
            Progress.objects.update_or_create(
                user=user,
                work=work,
                mode=progress.mode if progress else "default",
                defaults={"status": status},
            )
        Opinion.objects.update_or_create(
            user=user,
            work=work,
            experience=None,
            defaults={
                "rating": rating,
                "review_md": body,
                "follows_latest": False,
                "spoiler": meta.get("spoiler") in (True, "true"),
            },
        )
        counts["applied"] += 1
