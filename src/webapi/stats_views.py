"""Headline numbers: stats and summary (scope listens:read)."""

from django.contrib.auth.decorators import login_not_required
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apikeys.scopes import requires_scope
from webapi.helpers import longest_streak, user_listens
from webapi.params import bad_params, in_range, time_range, timezone_for
from webapi.serializers import LINKS, day_counts, ranked, totals

TOP_N = 5


def _ratio(a, b):
    """Return a / b, or 0 when b is 0."""
    return a / b if b else 0


def _seconds(qs):
    """Return the seconds listened: the sum of the track lengths."""
    ms = qs.aggregate(ms=Sum(Coalesce("song__duration_ms", "track_ms", 0)))["ms"]
    return (ms or 0) // 1000


def _distinct(qs, kind):
    """Return how many different things of a kind were heard."""
    link = LINKS[kind]
    heard = qs.filter(**{link + "__isnull": False}).values(link)
    return heard.order_by().distinct().count()


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def stats(request):
    """Headline numbers for a timeframe; active days and streak are all-time."""
    mine = user_listens(request.api_caller.user)
    qs = in_range(mine, *time_range(request))
    days = list(day_counts(mine, timezone_for(request)))
    listens = qs.count()
    counts = {kind: _distinct(qs, kind) for kind in LINKS}
    return JsonResponse(
        {
            "listen_count": listens,
            "track_count": counts["tracks"],
            "album_count": counts["albums"],
            "artist_count": counts["artists"],
            "minutes_listened": _seconds(qs) // 60,
            "days_active": len(days),
            "longest_streak": longest_streak(days),
            "avg_daily_plays": _ratio(listens, len(days)),
            "tracks_per_artist": _ratio(counts["tracks"], counts["artists"]),
            "albums_per_artist": _ratio(counts["albums"], counts["artists"]),
        }
    )


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def summary(request):
    """Top five of each kind plus totals, averages and firsts for a timeframe."""
    user = request.api_caller.user
    mine = user_listens(user)
    start, end = time_range(request)
    qs = in_range(mine, start, end)
    oldest = mine.order_by("listened_at").values_list("listened_at", flat=True)
    since = start or oldest.first()
    days = max(1, ((end or timezone.now()) - since).days) if since else 1
    top, unique, new = {}, {}, {}
    for kind in LINKS:
        top[kind], unique[kind] = ranked(user, kind, qs, 0, TOP_N)
        new[kind] = sum(
            (not start or row["first"] >= start) and (not end or row["first"] <= end)
            for row in totals(mine, kind).values()
        )
    minutes = _seconds(qs) // 60
    plays = qs.count()
    return JsonResponse(
        {
            "top_artists": top["artists"],
            "top_albums": top["albums"],
            "top_tracks": top["tracks"],
            "minutes_listened": minutes,
            "avg_minutes_listened_per_day": minutes // days,
            "plays": plays,
            "avg_plays_per_day": plays / days,
            "unique_tracks": unique["tracks"],
            "unique_albums": unique["albums"],
            "unique_artists": unique["artists"],
            "new_tracks": new["tracks"],
            "new_albums": new["albums"],
            "new_artists": new["artists"],
        }
    )
