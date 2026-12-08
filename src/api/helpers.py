import calendar
import logging
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime
from http import HTTPStatus as HTTP  # noqa: N814
from urllib.parse import urlencode

from dateutil.relativedelta import relativedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import NON_FIELD_ERRORS
from django.db.models import Count, F, OrderBy, OuterRef, Subquery
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.timezone import is_naive, localdate, make_aware
from rest_framework.exceptions import ParseError, ValidationError

from api.exceptions import ApiError
from app import sync
from app.config import get_sources as get_media_type_sources
from app.forms import get_update_form
from app.models import (
    TV,
    Anime,
    BasicMedia,
    BoardGame,
    Book,
    Comic,
    Episode,
    Game,
    Item,
    Manga,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from app.providers import services
from lists.models import CustomList, CustomListItem
from users.models import MediaSortChoices, MediaStatusChoices

logger = logging.getLogger(__name__)


class InvalidSortError(ValueError):
    """Raised when a requested sort is not supported."""


MEDIA_STATUS_MAP = {
    Status.PLANNING.value: 0,
    Status.IN_PROGRESS.value: 1,
    Status.PAUSED.value: 2,
    Status.COMPLETED.value: 3,
    Status.DROPPED.value: 4,
}

MEDIA_STATUS_CHOICES = [
    (value, Status(status).label) for status, value in MEDIA_STATUS_MAP.items()
]

MEDIA_TYPE_COMPLETE_MODEL_MAP = {
    MediaTypes.TV.value: TV,
    MediaTypes.SEASON.value: Season,
    MediaTypes.EPISODE.value: Episode,
    MediaTypes.MOVIE.value: Movie,
    MediaTypes.ANIME.value: Anime,
    MediaTypes.MANGA.value: Manga,
    MediaTypes.GAME.value: Game,
    MediaTypes.BOOK.value: Book,
    MediaTypes.COMIC.value: Comic,
    MediaTypes.BOARDGAME.value: BoardGame,
}

MEDIA_TYPE_COMPLETE_VALID_LIST = list(MEDIA_TYPE_COMPLETE_MODEL_MAP.keys())

MEDIA_TYPE_MODEL_MAP = {
    MediaTypes.TV.value: TV,
    MediaTypes.MOVIE.value: Movie,
    MediaTypes.ANIME.value: Anime,
    MediaTypes.MANGA.value: Manga,
    MediaTypes.GAME.value: Game,
    MediaTypes.BOOK.value: Book,
    MediaTypes.COMIC.value: Comic,
    MediaTypes.BOARDGAME.value: BoardGame,
}

MEDIA_TYPE_VALID_LIST = list(MEDIA_TYPE_MODEL_MAP.keys())

MAX_RESULT_LIMIT = 200

MAX_SEARCH_PROVIDER_PAGES = 10

SORT_DIRECTIONS = ("asc", "desc")

MEDIA_EXISTING_SORTS = [
    *MediaSortChoices.values,
    "id",
    "media_id",
    "media_type",
    "source",
    "season_number",
    "episode_number",
]

MEDIA_MANUAL_SORTS = [
    "added",
    "updated",
    "itemid",
]

EPISODE_SORTS = [
    "added",
    "end_date",
    "episode_number",
    "id",
    "itemid",
    "season_number",
    "title",
]

LIST_SORTS = [
    "items",
    "name",
    "new",
    "update",
]

VALID_SOURCES = {
    media_type: [
        *(source.value for source in get_media_type_sources(media_type)),
        Sources.MANUAL.value,
    ]
    for media_type in MEDIA_TYPE_COMPLETE_VALID_LIST
}

SOURCES_VALID_LIST = [source.value for source in Sources if source != Sources.MANUAL]

SOURCES_COMPLETE_VALID_LIST = [*SOURCES_VALID_LIST, Sources.MANUAL.value]


def resolve_collaborators(collaborator_ids):
    """Return the users for the given collaborator ids.

    Duplicated ids are ignored. Raise a ValidationError if any id doesn't match
    an existing user.
    """
    unique_ids = set(collaborator_ids)
    collaborators = get_user_model().objects.filter(id__in=unique_ids)
    if collaborators.count() != len(unique_ids):
        raise ValidationError(
            {"collaborators": ["One or more collaborator IDs are invalid."]},
        )
    return collaborators


def validate_media_path(
    media_type,
    source=None,
    *,
    child_type=None,
    complete=False,
    sync=False,
):
    """Raise a 400 ApiError if the media type or source of a request is invalid.

    `child_type` is the season or episode media type of the nested routes, which
    are only supported for TV shows. If `source` is None it is not checked, and
    with `sync` manual sources are rejected.
    """
    if not check_valid_type(media_type, complete=complete):
        msg = "Unsupported media type."
        raise ApiError(msg, HTTP.BAD_REQUEST)

    if child_type is not None and media_type != MediaTypes.TV.value:
        msg = (
            f"{child_type.capitalize()}s are supported only for "
            f"'{MediaTypes.TV.value}' media type."
        )
        raise ApiError(msg, HTTP.BAD_REQUEST)

    if source is None:
        return

    if sync and source == Sources.MANUAL.value:
        msg = "Manual items cannot be synced."
        raise ApiError(msg, HTTP.BAD_REQUEST)

    if not check_source_type(media_type, source):
        action = "sync" if sync else "query"
        msg = f"Cannot {action} `{source}` for `{media_type}` media type"
        raise ApiError(msg, HTTP.BAD_REQUEST)


def require_update_fields(validated_data):
    """Raise a ParseError if the request has no updatable fields.

    Unknown fields are dropped by the serializers, so an empty validated_data
    means that the request has nothing to update.
    """
    if not validated_data:
        msg = "No valid fields to update."
        raise ParseError(msg)


def get_form_errors(form):
    """Return the errors of a form as the field errors of a ValidationError."""
    return {
        "non_field_errors" if field == NON_FIELD_ERRORS else field: [
            error["message"] for error in field_errors
        ]
        for field, field_errors in form.errors.get_json_data().items()
    }


def validate_update(instance, validated_data):
    """Return the app form that applies the validated request fields to an instance.

    The form validates the updated instance like the web UI does. Raise a
    ValidationError for fields that can't be updated or be null, and with the
    errors of the form.
    """
    form = get_update_form(instance, validated_data)

    errors = {}
    for field, value in validated_data.items():
        if field not in form.fields:
            errors[field] = ["This field can't be updated for this media type."]
        elif value is None and not instance._meta.get_field(field).null:
            errors[field] = ["This field may not be null."]
    if errors:
        raise ValidationError(errors)

    if not form.is_valid():
        raise ValidationError(get_form_errors(form))
    return form


def save_update(form, detail):
    """Save the form of an update and refresh its instance from the DB.

    Raise a 400 ApiError with the given detail if the instance can't be saved.
    """
    try:
        form.save()
    except Exception as e:
        raise ApiError(detail, HTTP.BAD_REQUEST, exc=e) from e
    form.instance.refresh_from_db()


def sync_item_metadata(media_type, media_id, source, season_number=None):
    """Sync the metadata of an item, or raise a 429 ApiError if it was just synced."""
    try:
        sync.sync_metadata(media_type, media_id, source, season_number)
    except sync.RecentlySyncedError as error:
        msg = "The data was recently synced, please wait a few seconds."
        raise ApiError(
            msg,
            HTTP.TOO_MANY_REQUESTS,
            headers={"Retry-After": str(error.retry_after)},
        ) from None


# Actions of the permission checks of the lists, for their 403 messages
LIST_PERMISSION_ACTIONS = {
    CustomList.user_can_view: "view",
    CustomList.user_can_edit: "edit",
    CustomList.user_can_delete: "delete",
}


def get_custom_list(list_id, user, permission, prefetch=("items",)):
    """Return a custom list after checking that the user has a permission on it.

    `permission` is a `CustomList` check like `CustomList.user_can_edit`. Raise a
    404 ApiError if the list doesn't exist, and a 403 one if the user doesn't
    have the permission.
    """
    try:
        custom_list = (
            CustomList.objects.select_related("owner")
            .prefetch_related(*prefetch)
            .get(id=list_id)
        )
    except CustomList.DoesNotExist:
        msg = "List not found."
        raise ApiError(msg, HTTP.NOT_FOUND) from None

    if not permission(custom_list, user):
        action = LIST_PERMISSION_ACTIONS[permission]
        msg = f"You do not have permission to {action} this list."
        raise ApiError(msg, HTTP.FORBIDDEN)
    return custom_list


def fetch_episode_metadata(media_id, source, season_number, episode_number):
    """Fetch season metadata and locate one episode in it.

    Return the season metadata and the episode, or raise a 404 ApiError if the
    episode isn't in the season.
    """
    media_metadata = services.get_media_metadata(
        MediaTypes.SEASON.value,
        media_id,
        source,
        [season_number],
    )

    episode = None
    if media_metadata:
        episode = next(
            (
                obj
                for obj in media_metadata.get("episodes") or []
                if obj["episode_number"] == int(episode_number)
            ),
            None,
        )
    if not episode:
        msg = "Episode not found."
        raise ApiError(msg, HTTP.NOT_FOUND)
    return media_metadata, episode


def build_item_id(item):
    """Build the item_id string for the given item."""
    if not item:
        return None
    media_type = item.media_type
    children = ""

    if item.media_type == MediaTypes.SEASON.value:
        children = f"/{item.season_number}"
        media_type = MediaTypes.TV.value
    elif item.media_type == MediaTypes.EPISODE.value:
        children = f"/{item.season_number}/{item.episode_number}"
        media_type = MediaTypes.TV.value

    return f"{media_type}/{item.source}/{item.media_id}{children}"


def build_lists_by_item_id(user, objects):
    """Build a map of item id to list membership payload for serializer context.

    Items that aren't in any list are missing from the map. The memberships of
    all the objects are fetched with a single query.
    """
    item_ids = set()
    for obj in objects:
        item = obj if isinstance(obj, Item) else getattr(obj, "item", None)
        if item is not None:
            item_ids.add(item.id)

    return CustomListItem.objects.get_user_item_lists_map(user, item_ids)


def get_lists_by_number(user, media_id, source, numbers, *, season_number=None):
    """Return a map of season or episode number to its list memberships.

    Without `season_number` the numbers are season numbers of the show, otherwise
    they are episode numbers of that season. Numbers without lists are missing.
    """
    numbers = [number for number in numbers if number is not None]
    if not numbers:
        return {}

    if season_number is None:
        items = Item.objects.filter(
            media_type=MediaTypes.SEASON.value,
            season_number__in=numbers,
            episode_number__isnull=True,
        )
        number_field = "season_number"
    else:
        items = Item.objects.filter(
            media_type=MediaTypes.EPISODE.value,
            season_number=season_number,
            episode_number__in=numbers,
        )
        number_field = "episode_number"

    number_by_item_id = dict(
        items.filter(media_id=media_id, source=source).values_list("id", number_field),
    )
    lists_by_item_id = CustomListItem.objects.get_user_item_lists_map(
        user,
        list(number_by_item_id),
    )
    return {
        number_by_item_id[item_id]: lists for item_id, lists in lists_by_item_id.items()
    }


def get_latest_medias_by_item_id(user, items):
    """Return a map of item id to the user media shown for that item.

    It's equivalent to calling `BasicMedia.objects.filter_media_prefetch(...)
    .first()` for each item, but runs one query (plus prefetches) per media type
    instead of several queries per item. Untracked items are missing from the map.
    """
    items_by_type = {}
    for item in items:
        items_by_type.setdefault(item.media_type, []).append(item)

    medias_by_item_id = {}
    for media_type, type_items in items_by_type.items():
        model = MEDIA_TYPE_COMPLETE_MODEL_MAP.get(media_type)
        if model is None:
            continue

        user_filter = (
            {"related_season__user": user}
            if media_type == MediaTypes.EPISODE.value
            else {"user": user}
        )
        queryset = (
            model.objects.filter(item__in=type_items, **user_filter)
            .select_related("item")
            # Same order used by `.first()`
            .order_by(*(model._meta.ordering or ["pk"]))
        )
        queryset = BasicMedia.objects._apply_prefetch_related(queryset, media_type)

        for media in queryset:
            medias_by_item_id.setdefault(media.item_id, media)

    return medias_by_item_id


def build_parent_id(item):
    """Build the parent_id string for seasons and episodes."""
    if not item:
        return None
    tv = MediaTypes.TV.value
    if item.media_type == MediaTypes.SEASON.value:
        return f"{tv}/{item.source}/{item.media_id}"
    if item.media_type == MediaTypes.EPISODE.value and hasattr(item, "season_number"):
        return f"{tv}/{item.source}/{item.media_id}/{item.season_number}"
    return None


def check_valid_type(media_type, *, complete=False):
    """Check if the media type is valid."""
    if complete:
        return media_type in MEDIA_TYPE_COMPLETE_VALID_LIST
    return media_type in MEDIA_TYPE_VALID_LIST


def check_source_type(media_type, source):
    """Check the source is valid for the given media type."""
    if media_type in VALID_SOURCES:
        return source in VALID_SOURCES[media_type]
    return False


def order_media_queryset(queryset, direction):
    """Re-apply the queryset's primary ordering in the given direction."""
    primary, *tiebreakers = queryset.query.order_by
    if isinstance(primary, str):
        primary = F(primary.removeprefix("-"))
    elif isinstance(primary, OrderBy):
        primary = primary.expression

    if direction == "desc":
        primary = primary.desc(nulls_last=True)
    else:
        primary = primary.asc(nulls_last=True)
    return queryset.order_by(primary, *tiebreakers)


def fetch_media_list(user, media_type, status, sort_filter, search, direction="asc"):
    """Return a plain list of the requested media."""
    if media_type == MediaTypes.EPISODE.value:
        qs = Episode.objects.filter(related_season__user=user).select_related("item")
        if status and status != MediaStatusChoices.ALL:
            qs = qs.filter(related_season__status=status)
        if search:
            qs = qs.filter(item__title__icontains=search)
        return list(qs)

    qs = BasicMedia.objects.get_media_list(
        user=user,
        media_type=media_type,
        status_filter=status,
        sort_filter=sort_filter,
        search=search,
    )
    if sort_filter:
        qs = order_media_queryset(qs, direction)
    return list(qs)


def fetch_results_for_type(user, media_type, status, sort, direction, search):
    """Fetch and sort results for a specific media type.

    Raise InvalidSortError if the sort is not supported for the media type.
    """
    if sort and sort not in get_sorts(media_type):
        raise InvalidSortError

    db_sort = (
        sort
        if sort in MEDIA_EXISTING_SORTS and media_type != MediaTypes.EPISODE.value
        else ""
    )
    results = fetch_media_list(user, media_type, status, db_sort, search, direction)

    if db_sort:
        return results

    if sort:
        return apply_aggregated_sort(results, sort, direction)
    return results


def fetch_results_all_types(user, status, sort, direction, search, exclude):
    """Fetch and sort results across all media types.

    Raise InvalidSortError if the sort is not supported.
    """
    if sort and sort not in get_sorts(None):
        raise InvalidSortError

    excluded_set = {e.strip().lower() for e in exclude if e and e.strip()}
    allowed_types = [t for t in MEDIA_TYPE_VALID_LIST if t not in excluded_set]

    results = []
    for t in allowed_types:
        results.extend(fetch_media_list(user, t, status, "", search))

    if sort:
        return apply_aggregated_sort(results, sort, direction)
    return results


def get_item_lists(
    user,
    media_id,
    source,
    media_type,
    *,
    season_number=None,
    episode_number=None,
):
    """Return list membership payload for an item following API schema."""
    item = Item.objects.filter(
        media_id=media_id,
        source=source,
        media_type=media_type,
        season_number=season_number,
        episode_number=episode_number,
    ).first()

    if item is None or user is None:
        return []

    return CustomListItem.objects.get_user_item_lists(user, item)


def get_sorts(media_type=None):
    """Return the valid sorts for a media type, or for mixed media if None."""
    if media_type is None:
        return list(_AGGREGATED_SORT_KEYS)
    if media_type == MediaTypes.EPISODE.value:
        return EPISODE_SORTS.copy()
    return MEDIA_EXISTING_SORTS + MEDIA_MANUAL_SORTS


def get_media_status(status, *, reverse=False):
    """Transform the media status from integer to a valid class."""
    if reverse:
        reverse_map = {v: k for k, v in MEDIA_STATUS_MAP.items()}
        return reverse_map.get(status)
    return MEDIA_STATUS_MAP.get(status)


def get_progress_from_status(status):
    """Return the progress value based on the media status."""
    if status == MEDIA_STATUS_MAP["Completed"]:
        return 1
    return 0


def get_timeline(user_media):
    """Build a timeline of media consumption organized by month-year."""
    timeline = defaultdict(list)

    # Process each media type
    for media_type, queryset in user_media.items():
        if media_type == MediaTypes.TV.value:
            continue
        for media in queryset:
            local_start_date = localdate(media.start_date)
            local_end_date = localdate(media.end_date)

            if media.start_date and media.end_date:
                # add media to all months between start and end
                current_date = local_start_date
                while current_date <= local_end_date:
                    year = current_date.year
                    month = current_date.month
                    month_name = calendar.month_name[month]
                    month_year = f"{month_name} {year}"

                    timeline[month_year].append(media)

                    # Move to next month
                    current_date += relativedelta(months=1)
                    current_date = current_date.replace(day=1)
            elif media.start_date:
                # If only start date, add to the start month
                year = local_start_date.year
                month = local_start_date.month
                month_name = calendar.month_name[month]
                month_year = f"{month_name} {year}"

                timeline[month_year].append(media)
            elif media.end_date:
                # If only end date, add to the end month
                year = local_end_date.year
                month = local_end_date.month
                month_name = calendar.month_name[month]
                month_year = f"{month_name} {year}"

                timeline[month_year].append(media)

    # Convert to sorted dictionary with media sorted by start date
    # Create a list sorted by year and month in reverse order
    sorted_items = []
    for month_year, media_list in timeline.items():
        month_name, year_str = month_year.split()
        year = int(year_str)
        month = list(calendar.month_name).index(month_name)
        sorted_items.append((month_year, media_list, year, month))

    # Sort by year and month in reverse chronological order
    sorted_items.sort(key=lambda x: (x[2], x[3]), reverse=True)

    # Create the final result dictionary
    result = {}
    for month_year, media_list, _, _ in sorted_items:
        # Sort the media list using our custom sort key
        result[month_year] = sorted(media_list, key=time_line_sort_key, reverse=True)
    return result


def time_line_sort_key(media):
    """Sort media items in the timeline."""
    if media.end_date is not None:
        return localdate(media.end_date)
    return localdate(media.start_date)


def make_page_url(request, limit, new_offset):
    """Build a page URL with the given limit and offset."""
    params = {k: v for k, v in request.GET.items() if v is not None and v != ""}
    params["limit"] = str(limit)
    params["offset"] = str(new_offset)
    return request.build_absolute_uri(request.path + "?" + urlencode(params))


def paginate_data(request, results, limit, offset, *, total=None, sliced=False):
    """Paginate the results based on the limit and offset.

    If `sliced` is True, `results` is already the requested page.
    Returns raw paginated data without serialization.
    Serialization should be handled by the view.
    """
    total_count = len(results) if total is None else total
    start = offset
    end = offset + limit
    paginated = results if sliced else results[start:end]

    next_url = None
    prev_url = None
    if end < total_count:
        next_url = make_page_url(request, limit, end)
    if start > 0:
        prev_offset = max(0, start - limit)
        prev_url = make_page_url(request, limit, prev_offset)

    pagination = {
        "total": total_count,
        "limit": limit,
        "offset": offset,
        "next": next_url,
        "previous": prev_url,
    }
    return {"pagination": pagination, "results": paginated}


def parse_excluded_items(request):
    """Parse excluded items from the request query parameters."""
    exclude_param = request.GET.get("exclude", "")
    if exclude_param:
        return exclude_param.split(",")
    return []


def parse_limit_offset(request):
    """Parse and validate the limit and offset query params.

    Return the limit, capped to MAX_RESULT_LIMIT, and the offset. Raise a 400
    ApiError if they aren't valid.
    """
    raw_limit = request.GET.get("limit")
    raw_offset = request.GET.get("offset")

    try:
        limit = 20 if raw_limit in [None, ""] else int(raw_limit)
    except (TypeError, ValueError):
        msg = "Invalid limit parameter"
        raise ApiError(msg, HTTP.BAD_REQUEST) from None

    try:
        offset = 0 if raw_offset in [None, ""] else int(raw_offset)
    except (TypeError, ValueError):
        msg = "Invalid offset parameter"
        raise ApiError(msg, HTTP.BAD_REQUEST) from None

    if limit <= 0 or offset < 0:
        msg = "limit must be >0 and offset must be >=0"
        raise ApiError(msg, HTTP.BAD_REQUEST)

    return min(limit, MAX_RESULT_LIMIT), offset


def parse_status_param(status):
    """Parse and validate status parameter."""
    if not status:
        return MediaStatusChoices.ALL
    try:
        return get_media_status(int(status), reverse=True)
    except (TypeError, ValueError):
        return None


def fetch_search_results(
    media_type,
    query,
    source,
    limit,
    offset,
    user,
    *,
    presliced=False,
):
    """Search a provider and return the (results, total) tuple.

    Paginated providers are queried page by page until the requested offset and
    limit are covered, up to MAX_SEARCH_PROVIDER_PAGES pages. If `presliced` is
    True, the provider already applies limit and offset and only one request is
    made.
    """
    results = []
    last_response = None

    for page in range(1, MAX_SEARCH_PROVIDER_PAGES + 1):
        last_response = services.search(
            media_type,
            query,
            page,
            source,
            limit=limit,
            offset=offset,
            user=user,
            show_adult_titles=user.show_adult_titles,
        )
        if not isinstance(last_response, dict) or "results" not in last_response:
            break
        page_results = last_response.get("results", []) or []
        results.extend(page_results)

        total_pages = last_response.get("total_pages")
        if (
            presliced
            or not page_results
            or len(results) >= offset + limit
            or (total_pages and page >= total_pages)
        ):
            break

    total = (
        last_response.get("total_results") if isinstance(last_response, dict) else None
    )
    return results, total or len(results)


def get_month_range(year, month):
    """Return the first and last day for a given month."""
    first_day = date(year, month, 1)
    last_day = date(year, month, monthrange(year, month)[1])
    return first_day, last_day


def get_current_month_range():
    """Return the date range for the current month."""
    current = localdate()
    return get_month_range(current.year, current.month)


def resolve_calendar_date_range(start_date, end_date, month_q, year_q):
    """Resolve calendar query params into a concrete (first_day, last_day) tuple."""
    if start_date or end_date:
        parsed_start = try_parse_date(start_date) if start_date else None
        parsed_end = try_parse_date(end_date) if end_date else None

        first_day = parsed_start or date(1970, 1, 1)
        if parsed_end:
            return first_day, parsed_end
        if parsed_start:
            _, last_day = get_month_range(parsed_start.year, parsed_start.month)
            return first_day, last_day
        return first_day, get_current_month_range()[1]

    if not year_q:
        return get_current_month_range()

    year = int(year_q)
    if not month_q:
        return date(year, 1, 1), date(year, 12, 31)

    month = int(month_q)
    return get_month_range(year, month)


def try_parse_date(value):
    """Parse a date string and raise ValueError if invalid."""
    parsed = parse_date(value)
    if not parsed:
        msg = "Invalid date format"
        raise ValueError(msg)
    return parsed


def try_parse_datetime_input(value):
    """Parse an ISO date or datetime value for writable DateTimeField inputs."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
    else:
        parsed = parse_datetime(value)
        if parsed is None:
            parsed_date = parse_date(value)
            if parsed_date is None:
                msg = "Invalid date format"
                raise ValueError(msg)
            parsed = datetime.combine(parsed_date, datetime.min.time())

    if is_naive(parsed):
        parsed = make_aware(parsed)

    return parsed


# ---- Sorting ----


def parse_sort_filter(sort_filter):
    """Parse a `<field>[_asc|_desc]` sort string into a (field, direction) tuple.

    The direction suffix is optional and defaults to ascending.
    """
    if not sort_filter:
        return "", ""
    field, _, direction = sort_filter.rpartition("_")
    if field and direction in SORT_DIRECTIONS:
        return field, direction
    return sort_filter, "asc"


def itemid_key_compare(media):
    """Key function for sorting by item_id."""
    item = _item_from_result(media)
    media_type = getattr(item, "media_type", "")
    source = getattr(item, "source", "")
    media_id_raw = getattr(item, "media_id", "")
    media_id_key = str(media_id_raw).lower() if media_id_raw is not None else ""
    return (media_type, source, media_id_key)


def _item_from_result(media):
    """Return Item object from a media result or the result itself if it already is."""
    return getattr(media, "item", media)


def _item_attr_key(attr):
    """Return a key function reading an attribute of the result's Item."""
    return lambda media: getattr(_item_from_result(media), attr, None)


def _media_attr_key(attr):
    """Return a key function reading an attribute of the media result."""
    return lambda media: getattr(media, attr, None)


def _sort_media_id(media):
    """Return lowercased media_id key from both media and item objects."""
    media_id = getattr(_item_from_result(media), "media_id", None)
    return str(media_id).lower() if media_id is not None else None


def _sort_title(media):
    """Return lowercased title key from both media and item objects."""
    title = getattr(_item_from_result(media), "title", None)
    return title.lower() if isinstance(title, str) else None


_AGGREGATED_SORT_KEYS = {
    "added": _media_attr_key("created_at"),
    "end_date": _media_attr_key("end_date"),
    "episode_number": _item_attr_key("episode_number"),
    "id": _item_attr_key("id"),
    "itemid": itemid_key_compare,
    "media_id": _sort_media_id,
    "media_type": _item_attr_key("media_type"),
    "progress": _media_attr_key("progress"),
    "score": _media_attr_key("score"),
    "season_number": _item_attr_key("season_number"),
    "source": _item_attr_key("source"),
    "start_date": _media_attr_key("start_date"),
    "title": _sort_title,
    "updated": _media_attr_key("progressed_at"),
}


def apply_aggregated_sort(results, sort, direction):
    """Sort media and item results in python, keeping null values last.

    Raise InvalidSortError if the sort is not supported.
    """
    if sort not in _AGGREGATED_SORT_KEYS:
        raise InvalidSortError
    key = _AGGREGATED_SORT_KEYS[sort]

    keyed = [(key(result), result) for result in results]
    present = [pair for pair in keyed if pair[0] is not None]
    missing = [result for value, result in keyed if value is None]
    present.sort(key=lambda pair: pair[0], reverse=direction == "desc")
    return [result for _, result in present] + missing


def apply_list_sort(queryset, sort, sort_order):
    """Apply sorting to a List."""
    if not sort:
        return queryset

    if sort not in LIST_SORTS:
        return None

    sort = "id" if sort == "new" else sort

    ordering = ("-" if sort_order == "desc" else "") + sort

    if sort == "update":
        return queryset.annotate(
            update=Subquery(
                CustomListItem.objects.filter(
                    custom_list=OuterRef("pk"),
                )
                .order_by("-date_added")
                .values("date_added")[:1],
            ),
        ).order_by(ordering, "name")

    if sort == "items":
        items_ordering = "-items_count" if sort_order == "desc" else "items_count"
        return queryset.annotate(
            items_count=Count("items", distinct=True),
        ).order_by(items_ordering, "name")

    return queryset.order_by(ordering)
