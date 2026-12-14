"""Friends, shared plans and comments pages."""

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from catalog.models import Work
from ownership import standing
from social import access, wants
from social.models import Comment, Friendship, SharedPlan


def _try(request, call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except access.Denied as e:
        messages.error(request, str(e))
        return None


@login_required
def home(request):
    """Friends, requests and shared plans."""
    user = request.user
    friends = Friendship.objects.filter(status="accepted").filter(
        Q(from_user=user) | Q(to_user=user)
    )
    context = {
        "friends": friends.select_related("from_user", "to_user"),
        "incoming": Friendship.objects.filter(to_user=user, status="pending"),
        "plans": access.plans_for(user),
    }
    return render(request, "social/home.html", context)


@login_required
@require_POST
def friend_request(request):
    """Ask someone to be friends."""
    _try(request, access.request_friend, request.user, request.POST.get("username", ""))
    return redirect("ml_social")


@login_required
@require_POST
def friend_accept(request, friendship_id):
    """Accept a request sent to me."""
    _try(request, access.accept_friend, request.user, friendship_id)
    return redirect("ml_social")


@login_required
@require_POST
def plan_create(request):
    """Create a shared plan I own."""
    title = request.POST.get("title", "").strip()
    if title:
        plan = SharedPlan.objects.create(owner=request.user, title=title[:120])
        return redirect("ml_plan", plan.id)
    return redirect("ml_social")


@login_required
def plan_detail(request, plan_id):
    """Show a plan I own or belong to."""
    plan = _try(request, access.get_plan, request.user, plan_id)
    if plan is None:
        return redirect("ml_social")
    context = {
        "plan": plan,
        "items": plan.items.select_related("work", "added_by"),
        "members": plan.members.select_related("user"),
        "is_owner": plan.owner_id == request.user.id,
    }
    return render(request, "social/plan.html", context)


@login_required
@require_POST
def plan_member(request, plan_id):
    """Owner adds a friend."""
    plan = _try(request, access.get_plan, request.user, plan_id)
    if plan:
        _try(
            request,
            access.add_member,
            request.user,
            plan,
            request.POST.get("username", ""),
        )
    return redirect("ml_plan", plan_id)


@login_required
@require_POST
def plan_item(request, plan_id):
    """Add a work to a plan, or tick one off."""
    plan = _try(request, access.get_plan, request.user, plan_id)
    if plan is None:
        return redirect("ml_social")
    if request.POST.get("done"):
        plan.items.filter(pk=request.POST["done"]).update(done=True)
    else:
        work = get_object_or_404(Work, pk=request.POST.get("work", 0))
        access.add_item(request.user, plan, work, request.POST.get("note", "")[:200])
    return redirect("ml_plan", plan_id)


@login_required
def work_comments(request, work_id):
    """Comments I may see on a work, with a form to add one."""
    work = get_object_or_404(Work, pk=work_id)
    if request.method == "POST":
        parent = None
        if request.POST.get("parent"):
            parent = Comment.objects.filter(
                pk=request.POST["parent"], work=work
            ).first()
        body = request.POST.get("body", "").strip()
        if body:
            _try(
                request,
                access.add_comment,
                request.user,
                work,
                body,
                parent=parent,
                visibility=request.POST.get("visibility", "private"),
                spoiler=bool(request.POST.get("spoiler")),
            )
        target = request.POST.get("next", "")
        if url_has_allowed_host_and_scheme(target, allowed_hosts=None):
            return redirect(target)
        return redirect("ml_comments", work_id)
    comments = access.visible_comments(request.user, work).select_related("author")
    return render(request, "social/comments.html", {"work": work, "comments": comments})


@login_required
def wants_page(request):
    """My wants: what I mean to get to, with what I already hold marked."""
    kind = request.GET.get("kind", "")
    items = wants.wanted(request.user).order_by("-priority", "-created_at")
    kinds = sorted({i.work.kind for i in items})
    if kind:
        items = items.filter(work__kind=kind)
    items = list(items)
    ids = [i.work_id for i in items]
    held = standing.held_by_work(request.user, ids)
    available = standing.available_by_work(request.user, ids)
    for i in items:
        i.held = held.get(i.work_id, [])
        i.available = available.get(i.work_id, [])
        i.priority_label = wants.PRIORITIES.get(i.priority, "")
    return render(
        request,
        "social/wants.html",
        {"items": items, "kinds": kinds, "kind": kind},
    )


@login_required
@require_POST
def want_add(request, work_id):
    """Put a work on my wants."""
    work = get_object_or_404(Work, pk=work_id)
    try:
        priority = int(request.POST.get("priority", 0))
    except ValueError:
        priority = 0
    wants.add_want(request.user, work, request.POST.get("note", ""), priority)
    return _answer(request, work, "Added to wants", "ml_wants")


@login_required
@require_POST
def want_remove(request, work_id):
    """Take a work off my wants."""
    work = get_object_or_404(Work, pk=work_id)
    wants.remove_want(request.user, work)
    return _answer(request, work, "Removed from wants", "ml_wants")


@login_required
@require_POST
def want_start(request, work_id):
    """Start it: the want closes and the work is In progress."""
    work = get_object_or_404(Work, pk=work_id)
    wants.start(request.user, work)
    return _answer(request, work, "Started", "ml_work", work.id)


@login_required
@require_POST
def wants_bulk(request):
    """Apply one action to many wants: remove, start, or set the priority."""
    ids = [int(i) for i in request.POST.getlist("work") if i.isdigit()]
    action = request.POST.get("action", "")
    works = Work.objects.filter(pk__in=ids)
    count = 0
    for work in works:
        if action == "remove":
            wants.remove_want(request.user, work)
        elif action == "start":
            wants.start(request.user, work)
        elif action.startswith("priority:") and action[9:].isdigit():
            wants.wanted(request.user).filter(work=work).update(
                priority=int(action[9:])
            )
        else:
            messages.error(request, "Unknown action.")
            return redirect("ml_wants")
        count += 1
    messages.success(request, f"{action.split(':')[0].title()}: {count} wants.")
    return redirect("ml_wants")


def _answer(request, work, text, fallback, *args):
    """Answer an action: a refreshed status line for htmx, else a redirect."""
    if request.headers.get("HX-Request"):
        response = render(
            request,
            "ledger/_where.html",
            {
                "work": work,
                "where": standing.standing(request.user, work),
                "next_path": request.POST.get("next", ""),
            },
        )
        response["HX-Trigger"] = json.dumps({"ml:saved": text})
        return response
    return redirect(_back(request, fallback, *args))


def _back(request, fallback, *args):
    """Return a local address to go back to, else the named page."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, None):
        return target
    return reverse(fallback, args=args)
