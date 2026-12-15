"""History lists: artists, albums and songs, as Grid or List."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Max, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Lower
from django.shortcuts import render

from listens import stats
from listens.models import Artist, Release, Take, Track
from listens.views import _own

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


def _browse(request, kind, qs, lookup, name_field):
    """Shared list page: search, period, sort, Grid or List, pages."""
    period = request.GET.get("period", "all")
    q = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "plays")
    layout = "grid" if request.GET.get("layout") == "grid" else "list"
    live = _live(lookup, request.user, period)
    if q:
        qs = qs.filter(**{f"{name_field}__icontains": q})
    takes = Prefetch("takes", queryset=Take.objects.filter(user=request.user))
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


@login_required
def artists(request, username):
    """Every artist you have heard."""
    _own(request, username)
    cover = Release.objects.filter(artists=OuterRef("pk")).values("id")[:1]
    qs = Artist.objects.filter(user=request.user).annotate(
        sort_name=Lower("name"), cover_id=Subquery(cover)
    )
    ctx = _browse(request, "artist", qs, "tracks__listens__", "name")
    return render(request, "listens/browse.html", ctx)


@login_required
def albums(request, username):
    """Every album you have heard."""
    _own(request, username)
    qs = (
        Release.objects.filter(user=request.user)
        .annotate(sort_name=Lower("title"))
        .prefetch_related("artists")
    )
    ctx = _browse(request, "album", qs, "tracks__listens__", "title")
    return render(request, "listens/browse.html", ctx)


@login_required
def songs(request, username):
    """Every song you have heard."""
    _own(request, username)
    qs = Track.objects.filter(user=request.user).annotate(sort_name=Lower("title"))
    ctx = _browse(request, "song", qs, "listens__", "title")
    return render(request, "listens/browse.html", ctx)
