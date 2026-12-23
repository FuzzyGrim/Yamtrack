"""One artist, album or track: model, aliases, artists, interest and cover."""

from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET
from requests import RequestException

from apikeys.scopes import requires_scope
from listens import covers
from listens.models import Artist, Release
from webapi.helpers import error, user_listens
from webapi.params import bad_params, int_param
from webapi.serializers import KINDS, LINKS, full_models, parse_image_uuid

MAX_BUCKETS = 500
CACHE_SECONDS = 2_592_000
MISS_SECONDS = 3600
PLACEHOLDER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
    '<rect width="20" height="20" fill="#333"/></svg>'
)


def _row(request, kind, pk):
    """Return the caller's row, or None."""
    return KINDS[kind][0].objects.filter(user=request.api_caller.user, pk=pk).first()


def _missing(kind):
    return error(404, f"{kind[:-1]} with specified id could not be found")


@login_not_required
@requires_scope("listens:read")
@require_GET
def detail(request, kind, pk):
    """Return Koito's full artist, album or track."""
    found = full_models(request.api_caller.user, kind, [pk])
    return JsonResponse(found[0]) if found else _missing(kind)


@login_not_required
@requires_scope("listens:read")
@require_GET
def aliases(request, kind, pk):
    """Return the names a thing is known by, the shown one first."""
    row = _row(request, kind, pk)
    if row is None:
        return _missing(kind)
    name = row.name if kind == "artists" else row.title
    names = dict.fromkeys([name, *(getattr(row, "aliases", None) or [])])
    return JsonResponse(
        [
            {
                "id": row.id,
                "alias": alias,
                "source": "MediaLedger",
                "is_primary": alias == name,
            }
            for alias in names
        ],
        safe=False,
    )


@login_not_required
@requires_scope("listens:read")
@require_GET
def artists(request, kind, pk):
    """Return the full artists of an album or track."""
    row = _row(request, kind, pk)
    if row is None:
        return _missing(kind)
    ids = list(row.artists.order_by("name").values_list("pk", flat=True))
    found = full_models(request.api_caller.user, "artists", ids)
    return JsonResponse(found, safe=False)


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def interest(request, kind, pk):
    """Return listen counts in equal time buckets from the first listen to now."""
    buckets = int_param(request, "buckets")
    if not buckets:
        return error(400, "parameter 'buckets' must be an integer")
    buckets = min(buckets, MAX_BUCKETS)
    times = list(
        user_listens(request.api_caller.user)
        .filter(**{LINKS[kind]: pk})
        .order_by("listened_at")
        .values_list("listened_at", flat=True)
    )
    if not times:
        return JsonResponse([], safe=False)
    start = times[0]
    width = (timezone.now() - start) / buckets
    counts = [0] * buckets
    for when in times:
        counts[min(buckets - 1, int((when - start) / width))] += 1
    return JsonResponse(
        [
            {
                "bucket_start": (start + width * i).isoformat(),
                "bucket_end": (start + width * (i + 1)).isoformat(),
                "listen_count": count,
            }
            for i, count in enumerate(counts)
        ],
        safe=False,
    )


def _release(kind, pk):
    """Return the release whose cover stands for an album or artist image."""
    if kind == "artists":
        found = Release.objects.filter(artists__pk=pk)
        return found.order_by("-cover_url", "-nav_id", "pk").first()
    return Release.objects.filter(pk=pk).first()


# ponytail: one cover size for xs to xl; resize here if a client needs it.
@login_not_required
@require_GET
def image(request, image_id, filename):  # noqa: ARG001
    """Serve a cover, anonymous as in Koito; the id is signed, so not guessable."""
    found = parse_image_uuid(image_id)
    if found and found[0] == "artists":
        chosen = Artist.objects.filter(pk=found[1]).values_list("image_url", flat=True)
        if chosen.first():
            return HttpResponseRedirect(chosen.first())
    release = _release(*found) if found else None
    if release and release.cover_url:
        return HttpResponseRedirect(release.cover_url)
    miss = f"ml-cover-miss-{release.pk}" if release else ""
    if release and not cache.get(miss):
        try:
            data = covers.navidrome_image(release)
        except (RequestException, ValueError):
            data = None
        if data:
            response = HttpResponse(data[0], content_type=data[1])
            response["Cache-Control"] = f"public, max-age={CACHE_SECONDS}"
            return response
        cache.set(miss, 1, MISS_SECONDS)
    return HttpResponse(PLACEHOLDER, content_type="image/svg+xml")
