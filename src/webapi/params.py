"""Koito's query parameters: paging, timezone, timeframe and id filters."""

import functools
import json
import zoneinfo
from datetime import UTC, datetime, timedelta

from dateutil.relativedelta import relativedelta
from django.http import JsonResponse, QueryDict
from django.utils import timezone

from webapi.helpers import error

DEFAULT_LIMIT = 100
MAX_LIMIT = 500
PERIODS = {
    "day": relativedelta(days=1),
    "week": relativedelta(days=7),
    "month": relativedelta(months=1),
    "year": relativedelta(years=1),
    "all_time": None,
}
ID_LOOKUPS = {
    "artist_id": "song__artists__id",
    "album_id": "song__release_id",
    "track_id": "song_id",
}
MAX_ID = 2**63 - 1
MAX_YEAR = 9998


class BadParamError(ValueError):
    """A query parameter the caller got wrong."""


def bad_params(view):
    """Turn BadParamError raised inside a view into a 400."""

    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        """Call the view and report a bad parameter."""
        try:
            return view(request, *args, **kwargs)
        except BadParamError as exc:
            return error(400, str(exc))

    return wrapped


def body_data(request):
    """Return a write's fields from a JSON or form body. File uploads are refused."""
    files = None
    if request.content_type == "multipart/form-data":
        if request.method == "POST":
            data, files = request.POST, request.FILES
        else:
            data, files = request.parse_file_upload(request.META, request)
    elif request.content_type == "application/x-www-form-urlencoded":
        data = (
            request.POST
            if request.method == "POST"
            else QueryDict(request.body, encoding="utf-8")
        )
    else:
        try:
            data = json.loads(request.body or b"{}")
        except (ValueError, RecursionError) as exc:
            msg = "invalid JSON body"
            raise BadParamError(msg) from exc
        if not isinstance(data, dict):
            msg = "expected a JSON object"
            raise BadParamError(msg)
    if files:
        msg = "file uploads are not supported, send image_url"
        raise BadParamError(msg)
    return data


def text_field(data, name, maximum=500):
    """Return a required string field."""
    value = data.get(name)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= maximum:
        msg = f"{name} is required"
        raise BadParamError(msg)
    return value.strip()


def id_field(data, name):
    """Return a required positive id field (number or digit string)."""
    value = data.get(name)
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is not int or not 0 < value <= MAX_ID:
        msg = f"{name} must be a positive integer"
        raise BadParamError(msg)
    return value


def int_param(request, name, maximum=MAX_ID):
    """Return a whole number from 0 to maximum; 0 when absent. Anything else is bad."""
    raw = request.GET.get(name, "")
    if not raw:
        return 0
    if not (raw.isascii() and raw.isdigit()) or int(raw) > maximum:
        msg = f"invalid {name} parameter"
        raise BadParamError(msg)
    return int(raw)


def page_params(request):
    """Return (page, limit, offset). A limit over 500 falls back to 100."""
    values = []
    for name, default in (("page", 1), ("limit", DEFAULT_LIMIT)):
        try:
            number = int(request.GET.get(name, ""))
        except ValueError:
            number = default
        values.append(number)
    page = min(max(1, values[0]), MAX_ID // MAX_LIMIT)
    limit = values[1] if 0 < values[1] <= MAX_LIMIT else DEFAULT_LIMIT
    return page, limit, (page - 1) * limit


def envelope(items, total, page, limit):
    """Return Koito's paginated response."""
    return JsonResponse(
        {
            "items": items,
            "total_record_count": total,
            "items_per_page": limit,
            "has_next_page": (page - 1) * limit + len(items) < total,
            "current_page": page,
        }
    )


def timezone_for(request):
    """Return the zone from ?tz= or the tz cookie, else the server's."""
    for name in (request.GET.get("tz"), request.COOKIES.get("tz")):
        if not name:
            continue
        try:
            return zoneinfo.ZoneInfo(name)
        except (ValueError, OSError, zoneinfo.ZoneInfoNotFoundError):
            continue
    return timezone.get_current_timezone()


def _unix(request, name):
    """Return the datetime for a unix-seconds parameter, or None when absent."""
    seconds = int_param(request, name)
    if not seconds:
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=UTC)
    except (ValueError, OverflowError, OSError) as exc:
        msg = f"invalid {name} parameter"
        raise BadParamError(msg) from exc


def _calendar(request, tz):
    """Return (start, next_start) for year, month or week parameters, else None."""
    year = int_param(request, "year", MAX_YEAR)
    month = int_param(request, "month", 12)
    week = int_param(request, "week", 53)
    now = timezone.now().astimezone(tz)
    if month:
        year = year or now.year - (now.month < month)
        start = datetime(year, month, 1, tzinfo=tz)
        return start, start + relativedelta(months=1)
    if week:
        year = year or now.year - (now.isocalendar().week < week)
        jan4 = datetime(year, 1, 4, tzinfo=tz)
        start = jan4 + timedelta(weeks=week - 1, days=-jan4.weekday())
        return start, start + timedelta(weeks=1)
    if year:
        start = datetime(year, 1, 1, tzinfo=tz)
        return start, start + relativedelta(years=1)
    return None


def time_range(request):
    """Return (start, end), both inclusive; None means unbounded.

    Precedence as in Koito: from/to, then year/month/week, then period.
    """
    start, end = _unix(request, "from"), _unix(request, "to")
    if start or end:
        return start, end
    found = _calendar(request, timezone_for(request))
    if found:
        return found[0], found[1] - timedelta(microseconds=1)
    period = request.GET.get("period") or "all_time"
    if period not in PERIODS:
        msg = "period must be one of " + ", ".join(PERIODS)
        raise BadParamError(msg)
    back = PERIODS[period]
    return (timezone.now() - back if back else None), None


def in_range(qs, start, end):
    """Limit a listen queryset to the inclusive range."""
    if start:
        qs = qs.filter(listened_at__gte=start)
    if end:
        qs = qs.filter(listened_at__lte=end)
    return qs


def id_filter(request, qs, names):
    """Filter listens by the first of the named id parameters that is set."""
    ids = {name: int_param(request, name) for name in names}
    for name, value in ids.items():
        if value:
            return qs.filter(**{ID_LOOKUPS[name]: value})
    return qs
