"""A Markdown vault: one file per work, with version stamps for a safe round trip.

Every file carries `ml_id` (the work) and `ml_version` (the stamp of the stored
state when it was written). On import a file is applied only while the stored state
still has that stamp; a file written against older state is reported as a conflict
instead of overwriting newer changes (ADR-12: stamps, never file modification time).
"""

import json
import re
import zipfile
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.utils import timezone

from catalog.models import Work
from ledger.models import Opinion, Progress
from relations.models import Relation

FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)
LINKS = "\n## Links"
KEYS = ("title", "ml_id", "ml_version", "kind", "status", "rating", "spoiler", "tags")


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "untitled"


def _state(user, work_id):
    """Return the progress row, the standing opinion and the version stamp."""
    progress = Progress.objects.filter(user=user, work_id=work_id).first()
    opinion = Opinion.objects.filter(
        user=user, work_id=work_id, experience__isnull=True
    ).first()
    times = [x.updated_at for x in (progress, opinion) if x is not None]
    stamp = int(max(times).timestamp() * 1_000_000) if times else 0
    return progress, opinion, stamp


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


def _links(work):
    rows = Relation.objects.filter(from_work=work, status="accepted").select_related(
        "to_work"
    )
    return [f"- {r.type}: [[{r.to_work.title}]]" for r in rows]


def render(user, work):
    """Return (path, text) for one work."""
    progress, opinion, stamp = _state(user, work.id)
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
    body = (opinion.review_md if opinion else "") or ""
    links = _links(work)
    text = "\n".join(head) + body + "\n"
    if links:
        text += LINKS + "\n\n" + "\n".join(links) + "\n"
    return f"{work.kind}/{_slug(work.title)}-{work.id}.md", text


def export_vault(user):
    """Return zip bytes holding the whole vault plus an index.md."""
    buffer = BytesIO()
    index = ["# MediaLedger vault", ""]
    works = Work.objects.filter(id__in=tracked_work_ids(user)).order_by("kind", "title")
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for work in works.prefetch_related("external_ids"):
            path, text = render(user, work)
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
            _apply(user, meta, match.group(2).split(LINKS)[0].strip("\n"), counts, name)
    return counts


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
