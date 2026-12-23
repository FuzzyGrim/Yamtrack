"""Sharing pages: choose who sees what, and the read-only pages and feeds of it.

Every page here is built from social.privacy, which fails closed. A visitor who may
see nothing gets the same 404 as for a user who does not exist.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.contrib.auth.models import AnonymousUser
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.feedgenerator import Atom1Feed
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_safe

from catalog.models import Work
from ledger import richtext
from ledger.models import Opinion, Progress
from lists.models import CustomList
from social import access, privacy, wants
from social.models import Audience, Comment, Reaction
from users.models import User

FEED_SIZE = 50
RATING_SPAN = 5  # stored ratings are half stars out of five


def _entries(owner, viewer, work_ids=None):
    """Return the entries a viewer may see, newest first, hidden fields left out."""
    shown = privacy.visible_fields(owner, viewer)
    if work_ids is not None:
        shown = {k: v for k, v in shown.items() if k in work_ids}
    opinions = {
        o.work_id: o
        for o in Opinion.objects.filter(user=owner, work_id__in=shown, experience=None)
    }
    status = dict(
        Progress.objects.filter(user=owner, work_id__in=shown)
        .order_by("updated_at")
        .values_list("work_id", "status")
    )
    ratings = privacy.publishes(owner, "ratings", viewer)
    notes = privacy.publishes(owner, "notes", viewer)
    rows = []
    for work in Work.objects.filter(pk__in=shown).select_related("item"):
        opinion, fields = opinions.get(work.pk), shown[work.pk]
        rows.append(
            {
                "work": work,
                "status": status.get(work.pk, ""),
                "rating": opinion.rating
                if opinion and "rating" in fields and ratings
                else None,
                "review": opinion.review_md
                if opinion and "review" in fields and notes
                else "",
                "spoiler": bool(opinion and opinion.spoiler),
                "when": opinion.updated_at if opinion else work.created_at,
            }
        )
    return sorted(rows, key=lambda r: r["when"], reverse=True)


def _owner(username, section, viewer=None):
    """Return the user, or 404 when they switched this section off for the viewer."""
    owner = get_object_or_404(User, username=username, is_active=True)
    if not privacy.publishes(owner, section, viewer):
        raise Http404
    return owner


def _has_feed(owner):
    """Return True when feeds and sharing are on, since a feed carries shares."""
    return privacy.publishes(owner, "feeds") and privacy.publishes(owner, "shared")


def _feed_owner(username):
    """Feed readers are strangers: 404 unless feeds and sharing are both on."""
    owner = _owner(username, "feeds")
    if not _has_feed(owner):
        raise Http404
    return owner


def _with_reactions(owner, viewer, rows):
    """Add each entry's owner and reaction counts."""
    found = list(
        Reaction.objects.filter(owner=owner, work__in=[r["work"] for r in rows])
    )
    for row in rows:
        mine = [r for r in found if r.work_id == row["work"].pk]
        row["owner"] = owner
        row["reactions"] = [
            (
                value,
                label,
                sum(r.kind == value for r in mine),
                any(r.kind == value and r.user_id == viewer.pk for r in mine),
            )
            for value, label in Reaction.Kind.choices
        ]
    return rows


def _wants(owner, viewer):
    """Return the open wants of the owner that the viewer may see."""
    shown = privacy.visible_fields(owner, viewer)
    ids = [work_id for work_id, fields in shown.items() if "plan" in fields]
    return [i.work for i in wants.wanted(owner).filter(work_id__in=ids)]


def _preview(request, url):
    """Return the absolute address of a preview image, or an empty string."""
    if not url or url == settings.IMG_NONE:
        return ""
    return request.build_absolute_uri(url)


def _page(owner, viewer):
    """Return the entries and lists a viewer may see of one person."""
    entries = _entries(owner, viewer)
    lists = privacy.visible_lists(owner, viewer)
    for custom_list in lists:
        custom_list.url = privacy.list_url(owner.username, custom_list)
    return entries, lists


@login_not_required
@require_safe
def shared(request, username):
    """Everything of one person that you may see."""
    owner = _owner(username, "shared", request.user)
    entries, lists = _page(owner, request.user)
    if not entries and not lists and request.user != owner:
        raise Http404
    cover = entries[0]["work"].cover if entries else ""
    return render(
        request,
        "social/shared.html",
        {
            "owner": owner,
            "entries": _with_reactions(owner, request.user, entries),
            "lists": lists,
            "wants": _wants(owner, request.user),
            "preview": _preview(request, cover),
            "has_feed": _has_feed(owner)
            and bool(privacy.visible_fields(owner, AnonymousUser())),
        },
    )


@login_not_required
@require_safe
def shared_work(request, username, work_id):
    """One shared entry."""
    owner = _owner(username, "shared", request.user)
    key = request.GET.get("k", "")
    linked = privacy.has_link(owner, "work", work_id, key)
    viewer = privacy.Viewer(owner, request.user, link=linked)
    entries = _entries(owner, viewer, {work_id})
    if not entries:
        raise Http404
    comments = []
    if viewer.allows(Audience.PUBLIC) and privacy.publishes(
        owner, "notes", request.user
    ):
        comments = Comment.objects.filter(
            author=owner, work_id=work_id, visibility=Comment.Visibility.PUBLIC
        )
    return render(
        request,
        "social/shared.html",
        {
            "owner": owner,
            "entries": _with_reactions(owner, request.user, entries),
            "lists": [],
            "single": True,
            "link_key": key if linked else "",
            "comments": comments,
            "preview": _preview(request, entries[0]["work"].cover),
        },
    )


@login_not_required
@require_safe
def shared_list(request, username, list_id, slug=""):  # noqa: ARG001
    """Show a list somebody shared, as titles and covers."""
    owner = _owner(username, "shared", request.user)
    linked = privacy.has_link(owner, "list", list_id, request.GET.get("k"))
    who = privacy.Viewer(owner, request.user, link=linked)
    custom_list, items = _list_items(owner, request.user, list_id, who)
    items = list(items)
    privacy.list_people(custom_list, request.user, items)
    return render(
        request,
        "social/shared_list.html",
        {
            "owner": owner,
            "custom_list": custom_list,
            "items": items,
            "has_feed": _has_feed(owner),
            "show_notes": privacy.publishes(owner, "notes", request.user),
            "preview": _preview(request, items[0].image if items else ""),
        },
    )


def _list_items(owner, viewer, list_id, who=None):
    found = [c for c in privacy.visible_lists(owner, who or viewer) if c.pk == list_id]
    if not found:
        raise Http404
    hidden = privacy.item_q(privacy.hidden_works(owner, viewer), prefix="")
    items = found[0].items.exclude(hidden).order_by("customlistitem__list_item_id")
    if found[0].ranked:
        places = dict(found[0].customlistitem_set.values_list("item_id", "position"))
        items = sorted(
            items, key=lambda i: (places.get(i.pk) is None, places.get(i.pk) or 0)
        )
    return found[0], items


def _atom(request, title, link, rows):
    """Render rows of (title, path, text, when) as an Atom feed."""
    feed = Atom1Feed(
        title=title, link=request.build_absolute_uri(link), description=title
    )
    for name, path, text, when in rows:
        url = request.build_absolute_uri(path)
        feed.add_item(
            title=name,
            link=url,
            description=text,
            unique_id=url,
            updateddate=when,
        )
    response = HttpResponse(content_type=feed.content_type)
    feed.write(response, "utf-8")
    return response


@login_not_required
@require_safe
def feed(request, username):
    """Atom feed of the public entries. Feed readers are strangers."""
    owner = _feed_owner(username)
    dates = privacy.publishes(owner, "dates")
    entries = _entries(owner, AnonymousUser())[:FEED_SIZE]
    if not entries:
        raise Http404
    rows = [
        (
            e["work"].title,
            reverse("ml_shared_work", args=[owner.username, e["work"].pk]),
            "" if e["spoiler"] else richtext.redact(e["review"]),
            e["when"] if dates else None,
        )
        for e in entries
    ]
    link = reverse("ml_shared", args=[owner.username])
    return _atom(request, f"{owner.username} on MediaLedger", link, rows)


@login_not_required
@require_safe
def list_feed(request, username, list_id):
    """Atom feed of a public list."""
    owner = _feed_owner(username)
    custom_list, items = _list_items(owner, AnonymousUser(), list_id)
    link = reverse("ml_shared_list", args=[owner.username, list_id])
    added = dict(custom_list.customlistitem_set.values_list("item_id", "date_added"))
    if not privacy.publishes(owner, "dates"):
        added = {}
    rows = [
        (i.title, f"{link}#item-{i.pk}", "", added.get(i.pk)) for i in items[:FEED_SIZE]
    ]
    return _atom(request, f"{custom_list.name} by {owner.username}", link, rows)


@login_not_required
@require_safe
def shared_json(request, username):
    """Read-only JSON of what the viewer may see on the shared page."""
    owner = _owner(username, "shared", request.user)
    entries, lists = _page(owner, request.user)
    if not entries and not lists and request.user != owner:
        raise Http404
    link = request.build_absolute_uri
    return JsonResponse(
        {
            "user": owner.username,
            "entries": [_as_json(request, owner, e) for e in entries],
            "wants": [w.title for w in _wants(owner, request.user)],
            "lists": [{"name": c.name, "url": link(c.url)} for c in lists],
        }
    )


def _as_json(request, owner, entry):
    path = reverse("ml_shared_work", args=[owner.username, entry["work"].pk])
    return {
        "title": entry["work"].title,
        "kind": entry["work"].kind,
        "status": entry["status"],
        "rating": None if entry["rating"] is None else float(entry["rating"]),
        "review": "" if entry["spoiler"] else entry["review"],
        "url": request.build_absolute_uri(path),
    }


@login_required
@require_safe
def friends_feed(request):
    """Show what friends share with me, newest first."""
    rows = []
    friends = User.objects.filter(
        pk__in=access.friend_ids(request.user), is_active=True
    )
    for friend in friends:
        if not privacy.publishes(friend, "shared", request.user):
            continue
        entries = _entries(friend, request.user)[:FEED_SIZE]
        rows += _with_reactions(friend, request.user, entries)
    rows.sort(key=lambda r: r["when"], reverse=True)
    return render(request, "social/feed.html", {"entries": rows[:FEED_SIZE]})


@login_required
@require_safe
def compare(request, username):
    """Compare a friend's wants and ratings with mine."""
    friend = _owner(username, "shared", request.user)
    if friend.pk not in access.friend_ids(request.user):
        raise Http404
    theirs = {e["work"].pk: e for e in _entries(friend, request.user)}
    wanted = set(wants.wanted(request.user).values_list("work_id", flat=True))
    mine = dict(
        Opinion.objects.filter(
            user=request.user,
            experience=None,
            work_id__in=theirs,
            rating__isnull=False,
        ).values_list("work_id", "rating")
    )
    both_rated = [
        (theirs[pk]["work"], rating, theirs[pk]["rating"])
        for pk, rating in mine.items()
        if theirs[pk]["rating"] is not None
    ]
    return render(
        request,
        "social/compare.html",
        {
            "friend": friend,
            "both_want": [w for w in _wants(friend, request.user) if w.pk in wanted],
            "both_rated": both_rated,
            "match": _match(both_rated),
        },
    )


def _match(both_rated):
    """Return how close two people's ratings are, 0 to 100, or None."""
    if not both_rated:
        return None
    gap = sum(abs(mine - theirs) for _, mine, theirs in both_rated) / len(both_rated)
    return round(100 - float(gap) * 100 / RATING_SPAN)


def _back(request, fallback):
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts=None):
        return redirect(target)
    return redirect(fallback)


@login_required
@require_POST
def react(request, username, work_id):
    """React to somebody's shared entry; the same reaction again takes it back."""
    owner = _owner(username, "shared", request.user)
    kind = request.POST.get("kind", "")
    linked = privacy.has_link(owner, "work", work_id, request.POST.get("k"))
    who = privacy.Viewer(owner, request.user, link=linked)
    if (
        owner == request.user
        or kind not in Reaction.Kind.values
        or work_id not in privacy.visible_fields(owner, who)
    ):
        raise Http404
    mine = Reaction.objects.filter(user=request.user, owner=owner, work_id=work_id)
    old = mine.first()
    if old and old.kind == kind:
        old.delete()
        return _back(request, "ml_social")
    Reaction.objects.update_or_create(
        user=request.user, owner=owner, work_id=work_id, defaults={"kind": kind}
    )
    if old is None:
        title = Work.objects.get(pk=work_id).title
        access.notify(
            owner,
            f"{request.user.username} reacted to {title}",
            reverse("ml_shared_work", args=[owner.username, work_id]),
        )
    return _back(request, "ml_social")


@login_required
@require_POST
def set_visibility(request, work_id):
    """Save who sees my entry, rating and words on a work."""
    work = get_object_or_404(Work, pk=work_id)
    try:
        for field in privacy.FIELDS:
            if field in request.POST:
                audience, group = privacy.parse_choice(request.POST[field])
                privacy.set_entry(request.user, work, field, audience, group)
        messages.success(request, "Sharing saved.")
    except access.Denied as e:
        messages.error(request, str(e))
    return redirect("ml_work", work_id)


@login_required
@require_POST
def set_list_visibility(request, list_id):
    """Save who may read my list."""
    custom_list = get_object_or_404(CustomList, pk=list_id, owner=request.user)
    audience, group = privacy.parse_choice(request.POST.get("audience", ""))
    try:
        privacy.set_list(request.user, custom_list, audience, group)
    except access.Denied as e:
        messages.error(request, str(e))
    return redirect("list_detail", list_id)


@login_required
@require_POST
def groups(request):
    """Create or delete a friend group, or change who is in it."""
    user, post = request.user, request.POST
    gid = post.get("group", "")
    gid = int(gid) if gid.isdigit() else 0
    try:
        if post.get("action") == "create":
            privacy.make_group(user, post.get("name", ""))
        elif post.get("action") == "delete":
            privacy.delete_group(user, gid)
        elif post.get("action") in ("add", "remove"):
            privacy.set_group_member(
                user, gid, post.get("username", ""), add=post["action"] == "add"
            )
    except access.Denied as e:
        messages.error(request, str(e))
    return _back(request, "ml_social")
