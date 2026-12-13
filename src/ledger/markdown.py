"""Readable Markdown export and import: one file per work with a standing opinion."""

import json
import re
import zipfile
from decimal import Decimal
from io import BytesIO

from django.db import DatabaseError

from catalog.models import ExternalId
from ledger.models import Opinion

FRONT = re.compile(r"---\n(.*?)\n---\n\n?(.*)\Z", re.DOTALL)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "untitled"


def export_markdown(user):
    """Return zip bytes with a Markdown file per work that has a standing opinion."""
    buffer = BytesIO()
    standing = Opinion.objects.filter(
        user=user, experience__isnull=True, work__isnull=False
    ).select_related("work")
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for op in standing:
            work = op.work
            ids = ", ".join(f"{e.namespace}:{e.value}" for e in work.external_ids.all())
            front = [
                "---",
                f"title: {json.dumps(work.title)}",
                f"kind: {work.kind}",
                f"ids: {json.dumps(ids)}",
                f"rating: {op.rating if op.rating is not None else ''}",
                f"spoiler: {str(op.spoiler).lower()}",
                f"tags: {json.dumps(op.tags)}",
                "---",
                "",
            ]
            archive.writestr(
                f"{_slug(work.title)}-{work.id}.md",
                "\n".join(front) + (op.review_md or "") + "\n",
            )
    return buffer.getvalue()


def _find_work(ids_field):
    for token in json.loads(ids_field).split(", "):
        namespace, _, value = token.rpartition(":")
        if not namespace:
            continue
        ext = (
            ExternalId.objects.filter(namespace=namespace, value=value)
            .select_related("work")
            .first()
        )
        if ext:
            return ext.work
    return None


def import_markdown(user, data):
    """Apply rating, spoiler, tags and review from a zip made by export_markdown.

    A bad zip or a bad file raises ValueError.
    """
    try:
        return _import_markdown(user, data)
    except (
        zipfile.BadZipFile,
        KeyError,
        TypeError,
        ArithmeticError,
        DatabaseError,
    ) as e:
        msg = f"Malformed Markdown export: {type(e).__name__}"
        raise ValueError(msg) from e


def _import_markdown(user, data):
    applied = 0
    with zipfile.ZipFile(BytesIO(data)) as archive:
        for name in archive.namelist():
            match = FRONT.match(archive.read(name).decode())
            if not match:
                continue
            meta = dict(
                line.split(": ", 1)
                for line in match.group(1).splitlines()
                if ": " in line
            )
            work = _find_work(meta.get("ids", '""'))
            if work is None:
                continue
            rating = meta.get("rating", "")
            Opinion.objects.update_or_create(
                user=user,
                work=work,
                experience=None,
                defaults={
                    "rating": Decimal(rating) if rating else None,
                    "review_md": match.group(2).rstrip("\n"),
                    "spoiler": meta.get("spoiler") == "true",
                    "tags": json.loads(meta.get("tags", "[]")),
                },
            )
            applied += 1
    return applied
