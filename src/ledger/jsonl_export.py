"""Export one user's data as JSON lines."""

import json

from catalog.models import Edition, ExternalId, Part, Work
from ledger.spec import PERSONAL, SCHEMA, SUBJECT
from relations.models import FranchiseMembership, Relation


def _plain(value):
    simple = (bool, int, float, list, dict, str)
    return value if value is None or isinstance(value, simple) else str(value)


def _subject_ids(row):
    return {n: getattr(row, f"{n}_id") for n in SUBJECT if hasattr(row, f"{n}_id")}


def work_ids(user):
    """Ids of works the user has personal data on."""
    ids = set()
    for model, _fields in PERSONAL.values():
        for row in model.objects.filter(user=user):
            if row.work_id if hasattr(row, "work_id") else None:
                ids.add(row.work_id)
            for name in ("edition", "part"):
                sub = getattr(row, name, None) if hasattr(row, f"{name}_id") else None
                if sub is not None:
                    ids.add(sub.work_id)
    return ids


def _line(**record):
    return json.dumps(record, default=str)


def catalog_lines(ids):
    """Works, external ids, editions and parts for the given work ids."""
    for w in Work.objects.filter(id__in=ids).order_by("id"):
        yield _line(
            type="work",
            id=w.id,
            kind=w.kind,
            title=w.title,
            original_title=w.original_title,
            first_release_date=w.first_release_date,
            facets=w.facets,
            image=w.image,
        )
    for e in ExternalId.objects.filter(work_id__in=ids).order_by("id"):
        yield _line(
            type="external_id", work=e.work_id, namespace=e.namespace, value=e.value
        )
    for e in Edition.objects.filter(work_id__in=ids).order_by("id"):
        yield _line(
            type="edition",
            id=e.id,
            work=e.work_id,
            number=e.number,
            title=e.title,
            release_date=e.release_date,
        )
    for p in Part.objects.filter(work_id__in=ids).order_by("id"):
        yield _line(
            type="part",
            id=p.id,
            work=p.work_id,
            edition=p.edition_id,
            number=p.number,
            title=p.title,
        )


def graph_lines(ids):
    """Relations and franchise memberships among the given works."""
    for r in Relation.objects.filter(from_work_id__in=ids, to_work_id__in=ids):
        yield _line(
            type="relation",
            **{"from": r.from_work_id, "to": r.to_work_id},
            relation=r.type,
            source=r.source,
            confidence=r.confidence,
            status=r.status,
            canon=r.canon,
        )
    members = FranchiseMembership.objects.filter(work_id__in=ids)
    for m in members.select_related("franchise"):
        yield _line(
            type="membership",
            work=m.work_id,
            franchise=m.franchise.name,
            wikidata_qid=m.franchise.wikidata_qid,
            source=m.source,
        )


def export_jsonl(user):
    """Yield JSON lines holding everything personal to one user."""
    yield _line(type="header", schema=SCHEMA, user=user.username)
    ids = work_ids(user)
    yield from catalog_lines(ids)
    for name, (model, fields) in PERSONAL.items():
        for row in model.objects.filter(user=user).order_by("id"):
            rec = {"type": name, "id": row.id, **_subject_ids(row)}
            for f in fields:
                attr = "experience_id" if f == "experience" else f
                rec[f] = _plain(getattr(row, attr))
            yield _line(**rec)
    yield from graph_lines(ids)
