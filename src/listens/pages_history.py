"""History lists: artists, albums and songs, as Grid or List."""

from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.db.models import Count, Max, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Lower
from django.shortcuts import render

from listens import reader, stats
from listens.models import Artist, Listen, Release, Take, Track

PAGE = 48
SORTS = {"plays": "-plays", "recent": "-last", "name": "sort_name"}
PERIODS = [
    ("week", "7 days"),
    ("month", "30 days"),
    ("year", "365 days"),
    ("all", "All time"),
]


def _live(prefix, user, period):
    """Return the filter for this user's live listens in a period."""
    cond = Q(**{f"{prefix}deleted_at": None, f"{prefix}user": user})
    start = stats.since_period(period)
    if start:
        cond &= Q(**{f"{prefix}listened_at__gte": start})
    return cond


def _browse(request, page, kind, qs, lookup, name_field):
    """Shared list page: search, period, sort, Grid or List, pages."""
    period = request.GET.get("period", "all")
    q = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "plays")
    layout = "grid" if request.GET.get("layout") == "grid" else "list"
    owner = page["owner"]
    live = _live(lookup, owner, period)
    if reader.hidden(request, page):
        seen = reader.listens(request, page, Listen.objects.filter(user=owner))
        live &= Q(**{f"{lookup}pk__in": seen.values("pk")})
    if q:
        qs = qs.filter(**{f"{name_field}__icontains": q})
    takes = Prefetch(
        "takes", queryset=reader.words(page, Take.objects.filter(user=owner))
    )
    qs = (
        qs.annotate(
            plays=Count(lookup + "id", filter=live),
            last=Max(lookup + "listened_at", filter=live),
        )
        .filter(plays__gt=0)
        .order_by(SORTS.get(sort, "-plays"), name_field)
        .prefetch_related(takes)
    )
    keep = "&".join(f"{k}={v}" for k, v in request.GET.items() if k != "page" and v)
    return {
        **page,
        "kind": kind,
        "page": Paginator(qs, PAGE).get_page(request.GET.get("page")),
        "period": period,
        "periods": PERIODS,
        "q": q,
        "sort": sort,
        "layout": layout,
        "keep": keep,
        "tab": kind + "s",
        "section": "history",
    }


def search(request, query):
    """Answer the main search bar's Music choice: your artists, albums and songs."""
    q = query.strip()
    mine = {"user": request.user}

    def found(model, field):
        return model.objects.filter(**mine, **{f"{field}__icontains": q}).order_by(
            field
        )[:30]

    context = {
        "q": q,
        "media_type": "music",
        "artists": found(Artist, "name") if q else [],
        "albums": found(Release, "title").prefetch_related("artists") if q else [],
        "songs": found(Track, "title") if q else [],
    }
    return render(request, "listens/search.html", context)


@login_not_required
def artists(request, username):
    """Every artist you have heard."""
    page = reader.context(request, username)
    owner = page["owner"]
    cover = (
        Release.objects.filter(artists=OuterRef("pk"))
        .order_by("-cover_url", "pk")
        .values("id")[:1]
    )
    qs = Artist.objects.filter(user=owner).annotate(
        sort_name=Lower("name"), cover_id=Subquery(cover)
    )
    ctx = _browse(request, page, "artist", qs, "tracks__listens__", "name")
    return render(request, "listens/browse.html", ctx)


@login_not_required
def albums(request, username):
    """Every album you have heard."""
    page = reader.context(request, username)
    owner = page["owner"]
    qs = (
        Release.objects.filter(user=owner)
        .annotate(sort_name=Lower("title"))
        .prefetch_related("artists")
    )
    ctx = _browse(request, page, "album", qs, "tracks__listens__", "title")
    return render(request, "listens/browse.html", ctx)


@login_not_required
def songs(request, username):
    """Every song you have heard."""
    page = reader.context(request, username)
    owner = page["owner"]
    qs = Track.objects.filter(user=owner).annotate(sort_name=Lower("title"))
    ctx = _browse(request, page, "song", qs, "listens__", "title")
    return render(request, "listens/browse.html", ctx)
