"""A franchise as a watch order, a timeline of your dates and a graph."""

from django.apps import apps
from django.db.models import Max

from app.models import Episode, MediaTypes
from ledger.models import Experience
from relations.models import FranchiseMembership, Relation

ORDERS = (
    ("release", "Release"),
    ("story", "Story (chronological)"),
    ("recommended", "Recommended"),
)
FIELDS = {"story": "story_order", "recommended": "rec_order"}
COL, ROW, NODE_W, NODE_H = 230, 46, 190, 30
TITLE = 28


def ranks(node_ids, mode):
    """Return {work_id: place} saved for a watch order inside these franchises."""
    field = FIELDS.get(mode)
    if not field:
        return {}
    rows = (
        FranchiseMembership.objects.filter(franchise__in=node_ids)
        .exclude(**{field: None})
        .order_by(f"-{field}")
    )
    return dict(rows.values_list("work_id", field))


def save_order(node_ids, mode, work_ids):
    """Store a hand-made order on every membership of the listed works."""
    field = FIELDS[mode]
    for place, work_id in enumerate(work_ids):
        FranchiseMembership.objects.filter(
            franchise__in=node_ids, work_id=work_id
        ).update(**{field: place})


def _finished(user, works):
    """Return {work_id: newest finish date} from the tracker and the log."""
    found = {}

    def note(work_id, when):
        if when and (work_id not in found or when > found[work_id]):
            found[work_id] = when

    by_type = {}
    for work in works:
        if work.item_id:
            by_type.setdefault(work.item.media_type, {})[work.item_id] = work.pk
    for media_type, ids in by_type.items():
        if media_type == MediaTypes.TV.value:
            rows = Episode.objects.filter(
                related_season__user=user,
                related_season__related_tv__item_id__in=ids,
            ).values_list("related_season__related_tv__item_id")
        elif media_type == MediaTypes.EPISODE.value:
            continue
        else:
            rows = (
                apps.get_model("app", media_type)
                .objects.filter(user=user, item_id__in=ids)
                .values_list("item_id")
            )
        for item_id, when in rows.annotate(last=Max("end_date")).order_by():
            note(ids[item_id], when)
    for work_id, when in Experience.objects.filter(
        user=user, work__in=works, revoked_at=None
    ).values_list("work_id", "ended_at"):
        note(work_id, when)
    return found


def timeline(user, works):
    """Return the works you finished, oldest first, with the date."""
    dates = _finished(user, works)
    rows = [{"work": w, "date": dates[w.pk]} for w in works if w.pk in dates]
    return sorted(rows, key=lambda r: r["date"])


def graph(works):
    """Lay works out by kind (columns) in the given order and join related ones."""
    columns = sorted({w.kind for w in works})
    rows = dict.fromkeys(columns, 0)
    nodes = {}
    for work in works:
        nodes[work.pk] = {
            "work": work,
            "x": columns.index(work.kind) * COL + 5,
            "y": rows[work.kind] * ROW + 5,
            "label": work.title
            if len(work.title) <= TITLE
            else work.title[: TITLE - 2] + "..",
        }
        rows[work.kind] += 1
    edges = []
    for edge in Relation.objects.filter(from_work__in=nodes, to_work__in=nodes).exclude(
        status="rejected"
    ):
        a, b = nodes[edge.from_work_id], nodes[edge.to_work_id]
        left, right = sorted((a, b), key=lambda n: n["x"])
        same = a["x"] == b["x"]
        x1 = left["x"] + NODE_W
        x2 = right["x"] + NODE_W if same else right["x"]
        y1, y2 = left["y"] + NODE_H / 2, right["y"] + NODE_H / 2
        bend = 30 if same else (x2 - x1) / 2
        second = x2 + bend if same else x2 - bend
        edges.append(
            {
                "path": f"M{x1} {y1} C{x1 + bend} {y1} {second} {y2} {x2} {y2}",
                "title": f"{a['work'].title}: {edge.get_type_display()} of "
                f"{b['work'].title}",
            }
        )
    if not edges:
        return None
    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "width": len(columns) * COL,
        "height": max(rows.values()) * ROW + 10,
    }
