"""Bulk edit, inline cells and saved views. The same operations as the MCP tools."""

import json
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from app.models import MediaTypes
from catalog.models import Kind
from ledger import plans
from ledger.models import Plan, Progress, SavedView

PREVIEW_ROWS = 200
RATINGS = tuple(str(n / 2) for n in range(1, 11))


def _selector(post):
    terms = []
    for key in ("kind", "status", "tag"):
        value = post.get(key, "")
        if value:
            # "In progress" has a space; the selector splits on spaces
            terms.append(f"{key}={value.replace(' ', '_')}")
    terms += [f"title~{word}" for word in post.get("title", "").split()]
    return " ".join(terms)


@login_required
def bulk(request):
    """Show the form, the preview of a plan and the last plans."""
    user = request.user
    if request.method == "POST":
        assignments = {
            key: request.POST[f"set_{key}"]
            for key in plans.FIELDS
            if request.POST.get(f"set_{key}")
        }
        ids = [int(i) for i in request.POST.getlist("item") if i.isdigit()]
        # from select mode, nothing ticked must never mean "everything"
        if request.POST.get("source") == "list" and not ids:
            messages.error(request, "Select something first.")
            return redirect("ml_bulk")
        plans.sync(user, ids or None)
        selector = _selector(request.POST)
        if ids:
            selector = "item=" + ",".join(str(i) for i in ids)
        try:
            plan = plans.make_plan(
                user,
                selector,
                plans.parse_assignments([f"{k}={v}" for k, v in assignments.items()]),
            )
        except plans.PlanError as e:
            messages.error(request, str(e))
            return redirect("ml_bulk")
        response = redirect("ml_bulk")
        response["Location"] += "?" + urlencode({"plan": plan.pk})
        return response
    plan_id = request.GET.get("plan", "")
    plan = get_object_or_404(Plan, pk=plan_id, user=user) if plan_id.isdigit() else None
    return render(
        request,
        "ledger/bulk.html",
        {
            "plan": plan,
            "preview": plan.changes[:PREVIEW_ROWS] if plan else [],
            "needs_yes": plan and len(plan.changes) > plans.CONFIRM_ABOVE,
            "recent": Plan.objects.filter(user=user).order_by("-created_at")[:10],
            "kinds": Kind.choices,
            "statuses": Progress.Status.choices,
            "audiences": plans.AUDIENCES,
            "ratings": RATINGS,
        },
    )


@login_required
@require_POST
def cell(request):
    """Save one cell of the List view, through the same operations as bulk edit."""
    item = request.POST.get("item", "")
    field = request.POST.get("field", "")
    value = request.POST.get("value", "")
    if not item.isdigit() or field not in ("status", "rating"):
        return HttpResponse(status=400)
    plans.sync(request.user, [int(item)])
    try:
        assignments = plans.parse_assignments([f"{field}={value}"])
        if field == "rating" and value not in RATINGS:
            return HttpResponse(status=400)
        plan = plans.make_plan(request.user, f"item={item}", assignments)
        if plan.changes:
            plans.apply_plan(plan, confirmed=True)
        else:
            plan.delete()
    except plans.PlanError:
        return HttpResponse(status=400)
    response = HttpResponse(status=204)
    response["HX-Trigger"] = json.dumps({"ml:saved": "Saved"})
    return response


@login_required
@require_POST
def view_save(request):
    """Remember the filters of a list page under a name."""
    post = request.POST
    media_type = post.get("media_type", "")
    name = post.get("name", "").strip()[:60]
    if media_type not in MediaTypes.values or not name:
        messages.error(request, "Name the view.")
        return redirect("home")
    skip = ("csrfmiddlewaretoken", "name", "media_type")
    query = urlencode({k: v for k, v in post.items() if k not in skip and v})
    # the address is built here, so a saved view can never point anywhere else
    path = reverse("medialist", args=[request.user.username, media_type])
    SavedView.objects.update_or_create(
        user=request.user,
        media_type=media_type,
        name=name,
        defaults={"url": f"{path}?{query}"},
    )
    return redirect(f"{path}?{query}")


@login_required
@require_POST
def view_delete(request, view_id):
    """Forget one of my saved views."""
    view = get_object_or_404(SavedView, pk=view_id, user=request.user)
    view.delete()
    return redirect("medialist", request.user.username, view.media_type)


@login_required
@require_POST
def bulk_run(request, plan_id, action):
    """Apply or undo one of my plans."""
    plan = get_object_or_404(Plan, pk=plan_id, user=request.user)
    try:
        if action == "apply":
            plans.apply_plan(plan, confirmed=bool(request.POST.get("confirm")))
            messages.success(request, f"Applied {len(plan.changes)} changes.")
        elif action == "undo":
            plans.undo_plan(plan)
            messages.success(request, "Undone.")
    except plans.PlanError as e:
        messages.error(request, str(e))
    return redirect(f"/ml/bulk/?plan={plan.pk}")
