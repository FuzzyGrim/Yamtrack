"""Relation editing, the review queue, and franchise pages."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from catalog.models import Kind, Work
from ledger.models import Progress
from listens.stats import listens
from relations.models import Franchise, FranchiseMembership, Relation
from relations.sources import link

DONE = ("Completed", "Finished")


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
    return render(request, "relations/review.html", {"waiting": waiting[:200]})


@login_required
def franchises(request):
    """List franchises with how many works each holds."""
    rows = Franchise.objects.order_by("name")
    return render(request, "relations/franchises.html", {"franchises": rows})


def _order(works):
    """Order works by first release date, undated last, then title."""
    return sorted(
        works,
        key=lambda w: (w.first_release_date is None, w.first_release_date, w.title),
    )


@login_required
def franchise(request, franchise_id):
    """Show a franchise: members by kind, release order, your progress."""
    node = get_object_or_404(Franchise, pk=franchise_id)
    works = _order(
        m.work
        for m in FranchiseMembership.objects.filter(franchise=node).select_related(
            "work"
        )
    )
    mine = {
        p.work_id: p.status
        for p in Progress.objects.filter(user=request.user, work__in=works)
    }
    groups = {}
    for work in works:
        groups.setdefault(work.get_kind_display(), []).append(
            {"work": work, "status": mine.get(work.pk, "")}
        )
    summary = [
        {
            "kind": kind,
            "total": len(rows),
            "done": sum(r["status"] in DONE for r in rows),
        }
        for kind, rows in groups.items()
    ]
    chosen = request.GET.get("kind", "")
    context = {
        "franchise": node,
        "groups": {k: v for k, v in groups.items() if not chosen or k == chosen},
        "summary": summary,
        "order": [{"work": w, "status": mine.get(w.pk, "")} for w in works],
        "chosen": chosen,
    }
    return render(request, "relations/franchise.html", context)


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
        (a, listens(user).filter(Q(release__iexact=a.title)).count()) for a in albums
    ]
