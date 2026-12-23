"""First activity and the listen-activity graph (scope listens:read)."""

from datetime import UTC, date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta
from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apikeys.scopes import requires_scope
from webapi.helpers import current_streak, rfc3339, user_listens
from webapi.params import (
    MAX_YEAR,
    bad_params,
    id_filter,
    in_range,
    int_param,
    timezone_for,
)
from webapi.serializers import day_counts

DEFAULT_RANGE = 12
MAX_RANGE = 3650
STEPS = {
    "day": relativedelta(days=1),
    "week": relativedelta(weeks=1),
    "month": relativedelta(months=1),
    "year": relativedelta(years=1),
}


@login_not_required
@requires_scope("listens:read")
@require_GET
def first_activity(request):
    """Time of the user's first listen; the unix epoch when there are none."""
    first = (
        user_listens(request.api_caller.user)
        .order_by("listened_at")
        .values_list("listened_at", flat=True)
        .first()
    )
    first = first.astimezone(UTC) if first else datetime.fromtimestamp(0, tz=UTC)
    return JsonResponse({"time": rfc3339(first)})


def _floor(day, step):
    """Return the first date of the bucket a date falls in."""
    if step == "week":
        return day - timedelta(days=day.weekday())
    if step == "month":
        return day.replace(day=1)
    if step == "year":
        return day.replace(month=1, day=1)
    return day


def _span(request, step, today):
    """Return (first, last) dates covered by the activity graph."""
    year = int_param(request, "year", MAX_YEAR)
    month = int_param(request, "month", 12)
    count = min(int_param(request, "range") or DEFAULT_RANGE, MAX_RANGE)
    if year:
        first = date(year, month or 1, 1)
        length = relativedelta(months=1) if month else relativedelta(years=1)
        return first, first + length - timedelta(days=1)
    now = _floor(today, step)
    try:
        first = now - STEPS[step] * (count - 1)
    except (ValueError, OverflowError):
        first = now
    return first, now + STEPS[step] - timedelta(days=1)


@login_not_required
@requires_scope("listens:read")
@require_GET
@bad_params
def listen_activity(request):
    """Listen counts per bucket (empty ones included) and the current streak."""
    step = request.GET.get("step", "").lower()
    step = step if step in STEPS else "day"
    tz = timezone_for(request)
    today = timezone.now().astimezone(tz).date()
    first, last = _span(request, step, today)
    mine = id_filter(
        request,
        user_listens(request.api_caller.user),
        ("artist_id", "album_id", "track_id"),
    )
    bucket = _floor(first, step)
    since = datetime.combine(bucket, time.min, tzinfo=tz)
    until = datetime.combine(last, time.max, tzinfo=tz)
    heard = {}
    for day, n in day_counts(in_range(mine, since, until), tz).items():
        key = _floor(day, step)
        heard[key] = heard.get(key, 0) + n
    activity = []
    while bucket <= last:
        start = datetime.combine(bucket, time.min, tzinfo=tz)
        activity.append({"start_time": rfc3339(start), "listens": heard.get(bucket, 0)})
        bucket += STEPS[step]
    streak = current_streak(day_counts(mine, tz), today)
    return JsonResponse({"activity": activity, "streak": streak})
