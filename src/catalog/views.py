"""Duplicate works: list them and merge."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Min
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from app.models import BasicMedia, Status
from app.providers.services import ProviderAPIError
from catalog import details, facets, merge, radar, taxonomy
from catalog.models import (
    BookDetail,
    ComicDetail,
    CreatorFollow,
    Credit,
    Kind,
    Work,
)
from catalog.normalize import fold_text


@login_required
def creators(request):
    """List who made more than one of the works here."""
    rows = (
        Credit.objects.values("key")
        .annotate(shown=Min("name"), works=Count("work", distinct=True))
        .order_by("-works", "shown")
    )
    q = request.GET.get("q", "").strip()
    rows = rows.filter(key__contains=fold_text(q)) if q else rows.filter(works__gt=1)
    return render(request, "catalog/creators.html", {"rows": rows[:200], "q": q})


@login_required
def creator(request, name):
    """Everything one director, studio or author made, across media."""
    from listens.models import Artist  # noqa: PLC0415
    from relations.views import _mine  # noqa: PLC0415

    key = fold_text(name)[:200]
    found = list(Credit.objects.filter(key=key).select_related("work__item"))
    artist = Artist.objects.filter(user=request.user, key=key).first()
    if not found and not artist:
        raise Http404
    mine = _mine(request.user)
    groups = {}
    for credit in sorted(
        found, key=lambda c: (str(c.work.first_release_date or "9999"), c.work.title)
    ):
        groups.setdefault((credit.role, credit.work.get_kind_display()), []).append(
            {"work": credit.work, "status": mine.get(credit.work_id, "")}
        )
    return render(
        request,
        "catalog/creator.html",
        {
            "name": found[0].name if found else artist.name,
            "groups": sorted(groups.items()),
            "artist": artist,
            "followed": CreatorFollow.objects.filter(
                user=request.user, key=key
            ).exists(),
        },
    )


@login_required
@require_POST
def follow_creator(request, name):
    """Follow a creator, or stop following."""
    key = fold_text(name)[:200]
    mine = CreatorFollow.objects.filter(user=request.user, key=key)
    if mine.exists():
        mine.delete()
    elif key:
        CreatorFollow.objects.create(user=request.user, key=key, name=name[:200])
    return redirect("ml_creator", name=name)


@login_required
def release_radar(request):
    """Show new and coming releases of followed creators."""
    follows = list(CreatorFollow.objects.filter(user=request.user))
    rows, failed = radar.releases(request.user, follows)
    return render(
        request,
        "catalog/radar.html",
        {"follows": follows, "rows": rows, "failed": failed},
    )


@login_required
def duplicates(request):
    """List groups of works that look like the same thing."""
    return render(
        request, "ledger/duplicates.html", {"groups": merge.find_duplicates()}
    )


@login_required
@require_POST
def merge_works(request):
    """Merge the chosen works into the first one."""
    ids = [int(i) for i in request.POST.getlist("work") if i.isdigit()]
    works = {w.id: w for w in Work.objects.filter(id__in=ids)}
    ordered = [works[i] for i in ids if i in works]
    if len(ordered) < 2:  # noqa: PLR2004
        messages.error(request, "Pick at least two works.")
        return redirect("ml_duplicates")
    target = get_object_or_404(Work, pk=request.POST.get("target", ordered[0].id))
    for work in ordered:
        if work.pk != target.pk:
            merge.merge(target, work)
    messages.success(request, f"Merged into {target.title}.")
    return redirect("ml_duplicates")


COMIC_FIELDS = (
    "origin",
    "format",
    "demographic",
    "publication_status",
    "reading_direction",
)


@login_required
@require_POST
def edit_facets(request, work_id):
    """Save the typed book or comic facts of a work."""
    work = get_object_or_404(Work, pk=work_id)
    post = request.POST
    if work.kind == Kind.COMIC:
        detail, _ = ComicDetail.objects.get_or_create(work=work)
        for name in COMIC_FIELDS:
            choices = dict(ComicDetail._meta.get_field(name).choices)
            if post.get(name, "") in choices:
                setattr(detail, name, post.get(name, ""))
        detail.colour = {"yes": True, "no": False}.get(post.get("colour", ""))
        detail.authors = post.get("authors", "")[:500]
        detail.save()
    elif work.kind == Kind.BOOK:
        detail, _ = BookDetail.objects.get_or_create(work=work)
        detail.authors = post.get("authors", "")[:500]
        detail.isbn = post.get("isbn", "")[:20]
        detail.publisher = post.get("publisher", "")[:200]
        detail.narrator = post.get("narrator", "")[:200]
        detail.pages = int(post["pages"]) if post.get("pages", "").isdigit() else None
        detail.audiobook = bool(post.get("audiobook"))
        category = post.get("category", "")
        detail.category = category if category in taxonomy.names() else ""
        detail.save()
    elif work.kind == Kind.GAME:
        _edit_game(request, work)
    return redirect("ml_work", work_id=work.id)


def _count(text, limit=32767):
    """Return a whole number typed in a form, or None."""
    return int(text) if text.isdecimal() and int(text) <= limit else None


def _edit_game(request, work):
    """Save or fetch board game and visual novel facts."""
    post = request.POST
    action = post.get("detail", "")
    try:
        if action == "boardgame":
            details.save_board_game(
                work,
                {
                    name: _count(post.get(name, ""))
                    for name in ("min_players", "max_players", "minutes", "min_age")
                }
                | {"designers": post.get("designers", "")[:500]},
            )
        elif action == "visual_novel":
            details.save_visual_novel(
                work,
                {
                    "minutes": _count(post.get("minutes", ""), 100_000),
                    "developers": post.get("developers", "")[:500],
                },
            )
        elif action == "fill_boardgame":
            details.fill_board_game(work)
        elif action == "fill_visual_novel":
            details.fill_visual_novel(work, post.get("vndb_id", ""))
    except (ValueError, KeyError, OSError, ProviderAPIError) as e:
        messages.error(request, f"Could not fill the details: {e}")


@login_required
@require_POST
def omdb_ratings(request, work_id):
    """Fetch outside ratings of a film or show from OMDb."""
    work = get_object_or_404(Work, pk=work_id, kind__in=[Kind.MOVIE, Kind.SHOW])
    try:
        saved = details.fill_omdb(work)
    except (ValueError, KeyError) as e:
        messages.error(request, f"Ratings not fetched: {e}")
    except OSError:
        messages.error(request, "Could not reach OMDb.")
    else:
        messages.success(request, f"Saved {saved} ratings from OMDb.")
    return redirect("ml_work", work_id=work.id)


VISUAL = {
    "comics": ("Comics", ("western", "bd", "other")),
    "manga": ("Manga", ("manga",)),
    "manhwa": ("Manhwa", ("manhwa",)),
    "manhua": ("Manhua", ("manhua",)),
}
VISUAL_SORTS = {
    "title": "Title",
    "date_added": "Date added",
    "release_date": "Release date",
    "score": "Rating",
}


@login_required
def visual(request, shelf):
    """One origin across the manga and comic types, from the user's own lists."""
    if shelf not in VISUAL:
        raise Http404
    label, origins = VISUAL[shelf]
    user = request.user
    enabled = user.get_enabled_media_types()
    sort = request.GET.get("sort", "")
    sort = sort if sort in VISUAL_SORTS else "title"
    status = request.GET.get("status", "")
    status = status if status in Status.values else "All"
    rows = []
    # ponytail: two tables merged in memory, unpaginated; page it past a few thousand
    for media_type in ("manga", "comic"):
        if media_type not in enabled:
            continue
        found = (
            BasicMedia.objects.get_media_list(user, media_type, status, "")
            .filter(facets.origin_q(media_type, origins))
            .exclude(status__in=user.hidden_statuses_for(media_type))
        )
        if sort == "release_date":
            found = BasicMedia.objects._sort_media_list(found, sort, media_type)
        found = list(found)
        BasicMedia.objects.annotate_max_progress(found, media_type)
        rows += found

    keys = {
        "title": lambda m: m.item.title.casefold(),
        "date_added": lambda m: -m.created_at.timestamp(),
        "release_date": lambda m: -m.released.toordinal() if m.released else 0,
        "score": lambda m: -(m.score if m.score is not None else -1),
    }
    rows.sort(key=lambda m: (keys[sort](m), m.item.title.casefold()))
    adds = "comic" if shelf == "comics" else "manga"
    context = {
        "label": label,
        "add_types": [adds] if adds in enabled else [],
        "shelf": shelf,
        "rows": rows,
        "layout": user.update_preference("manga_layout", request.GET.get("layout")),
        "target_user": user,
        "sort": sort,
        "sorts": VISUAL_SORTS.items(),
        "status": status,
        "statuses": Status.choices,
    }
    return render(request, "catalog/visual.html", context)


@login_required
def browse(request):
    """Browse comics or books by their facets."""
    kind = request.GET.get("kind", Kind.COMIC)
    if kind == Kind.BOOK:
        works = Work.objects.filter(kind=Kind.BOOK).select_related("book", "item")
        if request.GET.get("audiobook"):
            works = works.filter(book__audiobook=True)
        value = request.GET.get("category", "")
        if value:
            works = works.filter(book__category=value)
        filters = [("category", "Category", [(n, n) for n in taxonomy.names()], value)]
    else:
        kind = Kind.COMIC
        works = Work.objects.filter(kind=Kind.COMIC).select_related("comic", "item")
        filters = []
        for name in COMIC_FIELDS:
            field = ComicDetail._meta.get_field(name)
            value = request.GET.get(name, "")
            if value and name == "origin":
                works = works.filter(facets.work_origin_q(value))
            elif value:
                works = works.filter(**{f"comic__{name}": value})
            filters.append((name, field.verbose_name.title(), field.choices, value))
    return render(
        request,
        "catalog/browse.html",
        {"kind": kind, "works": works[:300], "filters": filters},
    )
