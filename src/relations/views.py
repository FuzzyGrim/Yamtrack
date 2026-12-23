"""Relation editing, the review queue, and franchise pages."""

import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from app.models import CHILD_TYPES, Item, MediaTypes, Sources
from app.providers import services
from catalog.backfill import work_for_item
from catalog.models import Kind, Work
from ledger.models import Progress
from listens.stats import listens
from relations import map as tree_map
from relations.models import Franchise, FranchiseMembership, Relation
from relations.sources import link

DONE = ("Completed", "Finished")
MAX_DEPTH = 8


def _find(post):
    """Find a work by id or by a title typed in full or in part."""
    if post.get("to_id", "").isdigit():
        return Work.objects.filter(pk=post["to_id"]).first()
    title = post.get("to_title", "").strip()
    if not title:
        return None
    return (
        Work.objects.filter(title__iexact=title).first()
        or Work.objects.filter(title__icontains=title).first()
    )


@login_required
@require_POST
def add_relation(request, work_id):
    """Link this work to another one with a type."""
    work = get_object_or_404(Work, pk=work_id)
    other, kind = _find(request.POST), request.POST.get("type", "")
    if other is None or other.pk == work.pk or kind not in Relation.Type.values:
        messages.error(request, "Pick another work and a relation type.")
    else:
        link(work, other, kind)
        messages.success(request, f"Linked to {other.title}.")
    return redirect("ml_work", work_id=work.id)


@login_required
@require_POST
def decide(request, relation_id):
    """Accept or reject a harvested or suggested relation."""
    relation = get_object_or_404(Relation, pk=relation_id)
    verdict = request.POST.get("verdict")
    if verdict in ("accepted", "rejected"):
        relation.status = verdict
        relation.save(update_fields=["status"])
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts=None):
        return redirect(target)
    return redirect("ml_review")


@login_required
def review(request):
    """List relations waiting for a decision."""
    waiting = Relation.objects.filter(
        status__in=[Relation.Status.HARVESTED, Relation.Status.SUGGESTED]
    ).select_related("from_work", "to_work")
    guesses = waiting.filter(type=Relation.Type.ADDON)
    return render(
        request,
        "relations/review.html",
        {
            "guesses": guesses[:200],
            "waiting": waiting.exclude(type=Relation.Type.ADDON)[:200],
        },
    )


@login_required
def franchises(request):
    """List franchises, then series that belong to none."""
    top = Franchise.objects.filter(parent=None).prefetch_related("members__work")
    mine = _mine(request.user)
    cards = [_card(f, mine) for f in top.order_by("name")]
    return render(
        request,
        "relations/franchises.html",
        {
            "franchises": [c for c in cards if c["node"].kind == "franchise"],
            "series": [c for c in cards if c["node"].kind == "series"],
        },
    )


def _card(node, mine):
    """Summary of a franchise or series: posters, counts and how much is done."""
    works = {m.work for m in node.members.all()}
    for child in node.children.all():
        for sub in Franchise.objects.filter(pk__in=_subtree_ids(child)):
            works |= {m.work for m in sub.members.all()}
    done = sum(mine.get(w.pk, "") in DONE for w in works)
    return {
        "node": node,
        "total": len(works),
        "done": done,
        "percent": round(100 * done / len(works)) if works else 0,
        "series": node.children.count(),
        "posters": [w.cover for w in _order(works) if w.cover][:4],
    }


def _order(works, ranks=None):
    """Order by saved place, then first release date, undated last, then title."""
    ranks = ranks or {}
    return sorted(
        works,
        key=lambda w: (
            w.pk not in ranks,
            ranks.get(w.pk, 0),
            w.first_release_date is None,
            w.first_release_date or datetime.date.max,
            w.title,
        ),
    )


def _tree(node, mine, ranks=None):
    """Return a node with its own works, child trees and rolled-up progress."""
    own = _order((m.work for m in node.members.select_related("work")), ranks)
    kids = [_tree(c, mine, ranks) for c in node.children.order_by("name")]
    ids = {w.pk for w in own}
    for kid in kids:
        ids |= kid["ids"]
    return {
        "node": node,
        "own": [{"work": w, "status": mine.get(w.pk, "")} for w in own],
        "children": kids,
        "ids": ids,
        "done": (done := sum(mine.get(pk, "") in DONE for pk in ids)),
        "count": len(ids),
        "percent": round(100 * done / len(ids)) if ids else 0,
    }


def _mine(user):
    """Map work id to this user's status."""
    return dict(Progress.objects.filter(user=user).values_list("work_id", "status"))


@login_required
def franchise(request, franchise_id):
    """Show a franchise as a tree: sub-franchises, series and loose works."""
    node = get_object_or_404(Franchise, pk=franchise_id)
    mode = request.GET.get("order") or request.session.get("franchise_order")
    if mode not in dict(tree_map.ORDERS):
        mode = "release"
    request.session["franchise_order"] = mode
    mine = _mine(request.user)
    ids = _subtree_ids(node)
    ranks = tree_map.ranks(ids, mode)
    tree = _tree(node, mine, ranks)
    works = _order(
        Work.objects.filter(pk__in=tree["ids"]).select_related("item"), ranks
    )
    tree["next"] = next((w for w in works if mine.get(w.pk, "") not in DONE), None)
    trail, up = [], node.parent
    while up is not None and len(trail) < MAX_DEPTH:
        trail.insert(0, up)
        up = up.parent
    context = {
        "franchise": node,
        "tree": tree,
        "trail": trail,
        "others": Franchise.objects.exclude(pk__in=ids).order_by("name"),
        "orders": tree_map.ORDERS,
        "order": mode,
        "flat": [{"work": w, "status": mine.get(w.pk, "")} for w in works],
        "timeline": tree_map.timeline(request.user, works),
        "graph": tree_map.graph(works),
    }
    return render(request, "relations/franchise.html", context)


def _subtree_ids(node):
    """Ids of a node and everything below it."""
    ids, frontier = {node.pk}, [node.pk]
    while frontier:
        frontier = list(
            Franchise.objects.filter(parent__in=frontier)
            .exclude(pk__in=ids)
            .values_list("pk", flat=True)
        )
        ids.update(frontier)
    return ids


@login_required
@require_POST
def save_order(request, franchise_id):
    """Keep the order the owner dragged the works into."""
    node = get_object_or_404(Franchise, pk=franchise_id)
    mode = request.GET.get("order", "")
    if mode not in tree_map.FIELDS:
        return HttpResponseBadRequest("Release order cannot be changed")
    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    tree_map.save_order(_subtree_ids(node), mode, ids)
    return HttpResponse(status=204)


@login_required
@require_POST
def set_parent(request, franchise_id):
    """Move a franchise under another one, or to the top; never into itself."""
    node = get_object_or_404(Franchise, pk=franchise_id)
    pick = request.POST.get("parent", "")
    parent = Franchise.objects.filter(pk=pick).first() if pick.isdigit() else None
    if parent and parent.pk in _subtree_ids(node):
        messages.error(request, "A franchise cannot sit inside itself.")
    else:
        node.parent = parent
        node.save(update_fields=["parent"])
    return redirect("ml_franchise", franchise_id=node.id)


@login_required
@require_POST
def add_child(request, franchise_id):
    """Create a sub-franchise under this one."""
    node = get_object_or_404(Franchise, pk=franchise_id)
    name = request.POST.get("name", "").strip()
    if name:
        child, _ = Franchise.objects.get_or_create(name=name, parent=node)
        return redirect("ml_franchise", franchise_id=child.id)
    messages.error(request, "Name the sub-franchise.")
    return redirect("ml_franchise", franchise_id=node.id)


@login_required
@require_POST
def join_franchise(request, work_id):
    """Put a work in a franchise, creating the franchise when named new."""
    work = get_object_or_404(Work, pk=work_id)
    name = request.POST.get("name", "").strip()
    if not name:
        messages.error(request, "Name the franchise.")
        return redirect("ml_work", work_id=work.id)
    node = Franchise.objects.filter(
        name__iexact=name
    ).first() or Franchise.objects.create(name=name)
    FranchiseMembership.objects.get_or_create(franchise=node, work=work)
    return redirect("ml_franchise", franchise_id=node.id)


@login_required
@require_POST
def untracked(request):
    """Open a title's library page without tracking it, to file or relate it."""
    media_type = request.POST.get("media_type", "")
    source = request.POST.get("source", "")
    media_id = request.POST.get("media_id", "")
    if (
        media_type not in MediaTypes.values
        or media_type in CHILD_TYPES
        or source not in Sources.values
        or not media_id
    ):
        return HttpResponseBadRequest("Unknown title")
    item = Item.objects.filter(
        media_id=media_id, source=source, media_type=media_type
    ).first()
    if item is None:
        data = services.get_media_metadata(media_type, media_id, source)
        item, _ = Item.objects.get_or_create(
            media_id=media_id,
            source=source,
            media_type=media_type,
            defaults={"title": data["title"], "image": data["image"]},
        )
    return redirect("ml_work", work_id=work_for_item(item).id)


@login_required
@require_POST
def soundtrack(request, work_id):
    """Link an album as this work's soundtrack, creating the album if needed."""
    work = get_object_or_404(Work, pk=work_id)
    title = request.POST.get("album", "").strip()
    if not title:
        messages.error(request, "Give the album title.")
        return redirect("ml_work", work_id=work.id)
    album = Work.objects.filter(kind=Kind.ALBUM, title__iexact=title).first()
    album = album or Work.objects.create(kind=Kind.ALBUM, title=title)
    link(work, album, Relation.Type.SOUNDTRACK)
    return redirect("ml_work", work_id=work.id)


def soundtrack_plays(user, work):
    """Return [(album work, listen count)] for the work's soundtrack links."""
    albums = Work.objects.filter(
        relations_in__from_work=work, relations_in__type=Relation.Type.SOUNDTRACK
    ).exclude(relations_in__status=Relation.Status.REJECTED)
    return [
        (
            a,
            listens(user)
            .filter(Q(song__release__work=a) | Q(release__iexact=a.title))
            .count(),
        )
        for a in albums
    ]
