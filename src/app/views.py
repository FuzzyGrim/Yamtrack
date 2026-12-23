import json
import logging
from pathlib import Path
from urllib.parse import urlencode

import requests
from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required, login_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q, prefetch_related_objects
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from app import (
    activity,
    anime_format,
    config,
    details,
    entry_edit,
    formatters,
    game_records,
    helpers,
    history_processor,
    overview,
    platforms,
    public,
    sync,
    title_fields,
    title_notes,
    tracking,
    upnext,
)
from app import home as home_helpers
from app import share_card as share_card_png
from app import statistics as stats
from app.forms import EpisodeForm, get_form_class, stored_score, use_scale
from app.models import (
    CHILD_TYPES,
    TV,
    Anime,
    AnimeLink,
    BasicMedia,
    Episode,
    Item,
    MediaTypes,
    Season,
    Sources,
    Status,
    UserMessage,
)
from app.providers import manual, services, tmdb
from app.templatetags import app_tags
from catalog import credits as credit_rows
from catalog import facets
from catalog.backfill import KIND, work_for_item
from events.models import Event
from ledger import work_page
from ledger.models import SavedView
from listens import pages_history
from listens import stats as listen_stats
from ownership import addons, standing
from social import privacy
from users.models import (
    DateFormatChoices,
    HomeSortChoices,
    MediaSortChoices,
    MediaStatusChoices,
    User,
)

logger = logging.getLogger(__name__)


@require_GET
def home(request):
    """Home page with media items in progress and planning."""
    sort_by = request.user.update_preference("home_sort", request.GET.get("sort"))
    media_type_to_load = request.GET.get("load_media_type")
    section_to_load = request.GET.get("load_status", Status.IN_PROGRESS.value)
    hide_unreleased_param = request.GET.get("hide_unreleased")
    hide_unreleased = request.user.update_preference(
        "home_hide_unreleased",
        None if hide_unreleased_param is None else hide_unreleased_param == "true",
    )
    items_limit = 14

    # If this is an HTMX request to load more items for a specific media type
    if request.headers.get("HX-Request") and media_type_to_load:
        list_by_type = home_helpers.get_home_media_types(
            request,
            sort_by,
            section_to_load,
            items_limit,
            media_type_to_load,
            hide_unreleased=hide_unreleased,
        )
        return render(
            request,
            "app/components/home_grid.html",
            {
                "media_list": list_by_type.get(
                    media_type_to_load,
                    {"items": [], "total": 0},
                ),
                "home_status": section_to_load,
            },
        )

    home_sections = [
        home_helpers.build_home_section(
            section_key,
            home_helpers.get_home_media_types(
                request,
                sort_by,
                section_key,
                items_limit,
                hide_unreleased=hide_unreleased,
            ),
        )
        for section_key in (Status.IN_PROGRESS.value, Status.PLANNING.value)
    ]

    context = {
        "home_sections": home_sections,
        "current_sort": sort_by,
        "current_sort_label": dict(HomeSortChoices.choices).get(sort_by, sort_by),
        "sort_choices": HomeSortChoices.choices,
        "hide_unreleased": hide_unreleased,
        "items_limit": items_limit,
        "up_next": upnext.up_next(request.user),
        "airing": upnext.airing(request.user),
        "elsewhere": public.elsewhere(request.user),
        "recent_days": history_processor.build_journal_days(
            activity.recent(request.user), request.user
        ),
    }
    return render(request, "app/home.html", context)


def _saved(response):
    """Mark an htmx answer so the page shows a saved toast."""
    response["HX-Trigger"] = json.dumps({"ml:saved": str(_("Saved."))})
    return response


@require_POST
def progress_edit(request, media_type, instance_id):
    """Increase or decrease the progress of a media item from home page."""
    operation = request.POST["operation"]
    hide_unreleased = request.user.home_hide_unreleased
    home_status = request.POST.get("home_status")

    media = helpers.get_owned_media_or_404(
        request, media_type, instance_id, prefetch=True
    )

    if operation == "increase":
        media.increase_progress()
    elif operation == "decrease":
        media.decrease_progress()

    if media_type == MediaTypes.SEASON.value:
        # clear prefetch cache to get the updated episodes
        media.refresh_from_db()
        prefetch_related_objects(
            [media],
            Prefetch(
                "episodes",
                queryset=Episode.objects.select_related("item"),
            ),
            Prefetch(
                "item__event_set",
                queryset=Event.objects.all(),
                to_attr="prefetched_events",
            ),
        )

    if hide_unreleased and home_status == Status.IN_PROGRESS.value:
        if media_type == MediaTypes.SEASON.value:
            BasicMedia.objects.annotate_max_progress([media], media_type)
        BasicMedia.objects._annotate_next_event([media])

        if not home_helpers.is_active_in_progress_media(media):
            response = HttpResponse()
            response["HX-Retarget"] = f"#home-media-{media.item.media_type}-{media.id}"
            response["HX-Reswap"] = "delete"
            return _saved(response)

    context = {
        "media": media,
        "home_status": home_status,
    }
    return _saved(
        render(
            request,
            "app/components/progress_changer.html",
            context,
        )
    )


def _fall_back_to_all(request, target_user, media_type, load, status_filter, search):
    """Swap a saved filter that matches nothing for All, so the list is not blank."""
    queryset = load(status_filter)
    if status_filter == MediaStatusChoices.ALL or search or queryset.exists():
        return queryset, status_filter, None
    if request.user == target_user:
        target_user.update_preference(f"{media_type}_status", MediaStatusChoices.ALL)
    return load(MediaStatusChoices.ALL), MediaStatusChoices.ALL, status_filter


def _for_visitors(request, target_user, media_type, queryset):
    """Return (is_visitor_view, queryset): hidden games leave a visitor's list."""
    visitor = request.user != target_user or request.GET.get("preview") == "1"
    if visitor and media_type == MediaTypes.GAME.value:
        queryset = queryset.filter(hidden=False)
    if visitor:
        queryset = queryset.exclude(
            privacy.item_q(privacy.hidden_works(target_user, _as_viewer(request)))
        )
    if media_type == MediaTypes.ANIME.value and request.GET.get("kind") == "season":
        return visitor, queryset  # asking for seasons, so keep the linked ones
    return visitor, _hide_linked(target_user, media_type, queryset)


def _as_viewer(request):
    """Who is looking; a preview of my own page shows what a stranger gets."""
    return None if request.GET.get("preview") == "1" else request.user


def _public_sort(request, target_user, sort_filter):
    """Sort by title when the order would give away what the cards leave out."""
    if request.user == target_user and request.GET.get("preview") != "1":
        return sort_filter
    for key, sorts in (
        ("ratings", [MediaSortChoices.SCORE]),
        ("dates", [MediaSortChoices.START_DATE, MediaSortChoices.END_DATE]),
    ):
        if sort_filter in sorts and not privacy.publishes(target_user, key):
            return MediaSortChoices.TITLE
    return sort_filter


def _attach_private(request, target_user, visitor, page):
    """Blank the words a visitor may not read, and show holdings to the owner."""
    if visitor:
        privacy.blank_words(target_user, _as_viewer(request), page.object_list)
    _attach_held(request.user, target_user, page)


def _attach_held(viewer, user, page):
    """Put what the owner holds, tagged and warned about. Nobody else sees it."""
    if viewer != user:
        return
    title_notes.attach(user, page.object_list)
    held = standing.held_by_item(user, [m.item_id for m in page.object_list])
    for m in page.object_list:
        m.held = held.get(m.item_id, [])


def _attach_facts(request, user, media_type, page):
    """Put each game's account details on its list entry."""
    if media_type != MediaTypes.GAME.value or not privacy.publishes(
        user, "holdings", request.user
    ):
        return
    facts = game_records.account_facts(user, [m.item_id for m in page.object_list])
    for m in page.object_list:
        m.facts = facts.get(m.item_id, [])


def _hide_linked(user, media_type, queryset):
    """Leave out what shows under a parent: seasons, add-ons and editions.

    A guessed game add-on hides at once unless the user chose to wait for their
    acceptance; other editions only once accepted.
    """
    if media_type == MediaTypes.GAME.value:
        hidden = addons.addon_works(accepted_only=not user.hide_guessed_addons)
        return queryset.exclude(item__work__in=hidden)
    if media_type != MediaTypes.ANIME.value:
        return queryset.exclude(item__work__in=addons.addon_works(accepted_only=True))
    linked = AnimeLink.objects.filter(user=user).values("child_id")
    return queryset.exclude(item_id__in=linked)


def _by_system(request, target_user, media_type, queryset):
    """Filter games by system group. Default: your saved choice, else PC, Xbox, PS."""
    if media_type != MediaTypes.GAME.value:
        return queryset, []
    choice = request.GET.get("os")
    if choice is None:
        saved = target_user.public_os_filter
        choice = {"": ",".join(platforms.DEFAULT_GROUPS), "all": ""}.get(saved, saved)
    groups = platforms.parse_groups(choice)
    if not groups:
        return queryset, []
    return queryset.filter(platforms.group_q(groups)), groups


def _list_loader(request, target_user, media_type, sort_filter, search):
    """Return (load(status), found): the list query with all its filters on."""
    found = {}

    def load(status):
        queryset = BasicMedia.objects.get_media_list(
            user=target_user,
            media_type=media_type,
            status_filter=status,
            sort_filter=sort_filter,
            search=search,
        )
        found["visitor"], queryset = _for_visitors(
            request, target_user, media_type, queryset
        )
        if (
            search
            and found["visitor"]
            and not privacy.publishes(target_user, "notes", _as_viewer(request))
        ):
            # search also matches notes, which would give away hidden words
            queryset = queryset.filter(item__title__icontains=search)
        queryset, found["os"] = _by_system(request, target_user, media_type, queryset)
        queryset, found["facets"] = facets.apply(media_type, request.GET, queryset)
        if request.user == target_user:
            queryset, mine = title_notes.filter_list(target_user, request.GET, queryset)
            found["facets"].update(mine)
        return queryset.exclude(status__in=target_user.hidden_statuses_for(media_type))

    return load, found


def _facet_rows(media_type, active, keep, extra=()):
    """Return the facet pill rows of a list: [{label, pills}] with their links."""

    def href(values):
        return "?" + urlencode({**keep, **values})

    rows = []
    declared = [(f.key, f.label, f.choices) for f in facets.declared(media_type)]
    for key, label, choices in [*declared, *extra]:
        rest = {k: v for k, v in active.items() if k != key}
        pills = [(_("All"), href(rest), key not in active)]
        pills += [
            (name, href({**rest, key: value}), active.get(key) == value)
            for value, name in choices
        ]
        rows.append({"label": label, "pills": pills})
    return rows


def _anime_movie_count(user, media_type):
    """Movies page: how many anime films the user has, shown as a link to them."""
    if media_type != MediaTypes.MOVIE.value:
        return 0
    return Anime.objects.filter(user=user).filter(anime_format.kind_q("movie")).count()


def _os_pills(active):
    """Return [(label, is_on, os_value_after_click)] so each pill toggles a group."""
    pills = []
    for key, label, _systems in platforms.GROUPS:
        after = [k for k in active if k != key] if key in active else [*active, key]
        pills.append((label, key in active, ",".join(after)))
    return pills


def _status_tabs(user, media_type, current):
    """Return [(value, label, count, active)] for the tabs above a list."""
    model = apps.get_model("app", media_type)
    counts = dict(
        _hide_linked(user, media_type, model.objects.filter(user=user))
        .exclude(status__in=user.hidden_statuses_for(media_type))
        .values_list("status")
        .annotate(n=Count("id"))
        .order_by()
    )
    tabs = [
        (MediaStatusChoices.ALL.value, _("All"), sum(counts.values()), current == "All")
    ]
    tabs += [
        (value, label, counts[value], current == value)
        for value, label in config.statuses_for(media_type, user)
        if counts.get(value)
    ]
    return tabs


@login_required
@require_POST
def set_public_os(request):
    """Save which system the public game list shows by default."""
    groups = platforms.parse_groups(request.POST.get("os", ""))
    request.user.public_os_filter = ",".join(groups) or "all"
    request.user.save(update_fields=["public_os_filter"])
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts=None):
        return redirect(target)
    return redirect("home")


@login_not_required
@require_GET
def media_list(request, username, media_type):
    """Return the media list page."""
    target_user = get_object_or_404(User, username=username)

    # if user is looking at own page then update preferences
    if request.user == target_user:
        layout = target_user.update_preference(
            f"{media_type}_layout",
            request.GET.get("layout"),
        )
        sort_filter = target_user.update_preference(
            f"{media_type}_sort",
            request.GET.get("sort"),
        )
        status_filter = target_user.update_preference(
            f"{media_type}_status",
            request.GET.get("status"),
        )
    else:
        # privacy check then media type check
        section = "game" if media_type == MediaTypes.GAME.value else "media"
        if target_user.profile_private or not privacy.publishes(target_user, section):
            msg = "User not found"
            raise Http404(msg)

        enabled_media_types = target_user.get_enabled_media_types()
        if not enabled_media_types:
            msg = "User doesn't have any media types enabled"
            raise Http404(msg)

        if media_type not in enabled_media_types:
            return redirect(
                "medialist",
                username=target_user.username,
                media_type=enabled_media_types[0],
            )

        layout = target_user.get_valid_preference(
            f"{media_type}_layout",
            request.GET.get("layout"),
        )
        sort_filter = target_user.get_valid_preference(
            f"{media_type}_sort",
            request.GET.get("sort"),
        )
        status_filter = target_user.get_valid_preference(
            f"{media_type}_status",
            request.GET.get("status"),
        )

    search_query = request.GET.get("search", "")
    page = request.GET.get("page", 1)

    sort_filter = _public_sort(request, target_user, sort_filter)

    # Prepare status filter for database query
    hidden_statuses = target_user.hidden_statuses_for(media_type)
    if not status_filter or status_filter in hidden_statuses:
        status_filter = MediaStatusChoices.ALL

    # Get media list with filters applied
    load, found = _list_loader(
        request, target_user, media_type, sort_filter, search_query
    )

    media_queryset, status_filter, fell_back_from = _fall_back_to_all(
        request, target_user, media_type, load, status_filter, search_query
    )
    visitor, os_filter, active = found["visitor"], found["os"], found["facets"]

    # Paginate results
    items_per_page = 32
    paginator = Paginator(media_queryset, items_per_page)
    media_page = paginator.get_page(page)

    BasicMedia.objects.annotate_max_progress(
        media_page.object_list,
        media_type,
    )

    _attach_facts(request, target_user, media_type, media_page)
    _attach_private(request, target_user, visitor, media_page)

    context = {
        "visitor": visitor,
        "preview": request.GET.get("preview") == "1",
        "media_type": media_type,
        "media_type_plural": app_tags.media_type_readable_plural(media_type).lower(),
        "media_list": media_page,
        "current_layout": layout,
        "layout_class": ".media-grid" if layout == "grid" else ".ml-list",
        "current_sort": sort_filter,
        "current_status": status_filter,
        "sort_choices": MediaSortChoices.choices,
        "status_choices": [
            (MediaStatusChoices.ALL.value, MediaStatusChoices.ALL.label),
            *[
                choice
                for choice in config.statuses_for(media_type, target_user)
                if choice[0] not in hidden_statuses
            ],
        ],
        "target_user": target_user,
        "fell_back_from": fell_back_from,
        "status_tabs": _status_tabs(target_user, media_type, status_filter),
        "os_filter": ",".join(os_filter),
        "os_pills": _os_pills(os_filter),
        "os_choices": platforms.GROUPS if media_type == MediaTypes.GAME.value else [],
        "facet_query": "".join(f"&{k}={v}" for k, v in active.items()),
        "facet_active": active,
        "facet_rows": _facet_rows(
            media_type,
            active,
            {
                "status": status_filter,
                "layout": layout,
                **({"os": ",".join(os_filter)} if os_filter else {}),
            },
            title_notes.choices(target_user) if request.user == target_user else (),
        ),
        "anime_movies": _anime_movie_count(target_user, media_type),
        **_list_tools(request, target_user, media_type),
    }

    # Handle HTMX requests for partial updates. Soft-navigation requests (e.g.
    # after saving from an edit modal) need the full page for the body swap.
    if request.headers.get("HX-Request") and not request.headers.get(
        "X-Soft-Navigation"
    ):
        # Filtering from empty list
        if request.headers.get("HX-Target") == "empty_list":
            # If still empty, keep user in the same page
            if not media_page.object_list:
                return HttpResponse(status=204)
            response = HttpResponse()
            response["HX-Redirect"] = reverse(
                "medialist", args=[target_user.username, media_type]
            )
            return response
        if layout == "grid":
            template_name = "app/components/media_grid_items.html"
        else:
            template_name = "app/components/media_row_items.html"
    else:
        template_name = "app/media_list.html"

    return render(request, template_name, context)


def _list_tools(request, target_user, media_type):
    """Return what my own list page needs to select, edit and save views."""
    if (
        request.user != target_user
        or request.GET.get("preview") == "1"
        or media_type in CHILD_TYPES
    ):
        return {"can_select": False}
    scale = request.user.rating_scale
    return {
        "can_select": True,
        "cell_statuses": config.statuses_for(media_type),
        "cell_ratings": formatters.rating_choices(scale),
        "saved_views": SavedView.objects.filter(
            user=request.user, media_type=media_type
        ),
    }


def _search_in_order(user, media_type, query, page, order):
    """Try each source while one fails or finds nothing; return (data, source)."""
    failure = empty = None
    for source in order:
        try:
            data = services.search(
                media_type,
                query,
                page,
                source,
                show_adult_titles=user.show_adult_titles,
            )
        except (services.ProviderAPIError, requests.RequestException) as e:
            logger.warning("Search on %s failed, trying the next source", source)
            failure = failure or e
            continue
        if data.get("results"):
            return data, source
        empty = empty or (data, source)
    if empty:
        return empty
    raise failure


@require_GET
def media_search(request):
    """Return the media search page."""
    if "q" not in request.GET or "media_type" not in request.GET:
        return redirect("home")
    if request.GET["media_type"] == "music":
        return pages_history.search(request, request.GET["q"])
    media_type = request.user.update_preference(
        "last_search_type",
        request.GET["media_type"],
    )
    query = request.GET["q"]
    page = int(request.GET.get("page", 1))
    layout = request.GET.get("layout", "grid")

    # only receives source when searching with secondary source
    chosen = request.GET.get("source")
    order = (
        [chosen]
        if chosen
        else [
            s.value
            for s in config.get_source_order(media_type, request.user.default_sources)
        ]
    )
    try:
        data, source = _search_in_order(request.user, media_type, query, page, order)
    except (services.ProviderAPIError, requests.RequestException):
        messages.error(
            request, _("No search provider could be reached. Try again soon.")
        )
        data, source = {"results": [], "total_results": 0}, order[0]

    # Enrich search results with user tracking data
    if data.get("results"):
        data["results"] = helpers.enrich_items_with_user_data(
            request, data["results"], "search"
        )

    context = {
        "data": data,
        "source": source,
        "media_type": media_type,
        "layout": layout,
    }

    return render(request, "app/search.html", context)


def _work_context(
    user, source, media_type, media_id, season_number=None, instance=None
):
    """Return what the catalog knows about this media, empty when it is unknown.

    A tracked title gets its catalog row here, so every medium has a work page.
    """
    work = work_page.for_item(source, media_type, media_id, season_number)
    item = getattr(instance, "item", None)
    if work is None and item is not None and item.media_type in KIND:
        work = work_for_item(item)
    return work_page.context(user, work) if work else {}


def _anime_item(source, media_type, media_id, metadata, instance):
    """Return the Item of an anime page, so it can be placed without tracking it."""
    if media_type != MediaTypes.ANIME.value:
        return None
    if instance:
        return instance.item
    item, _created = Item.objects.get_or_create(
        media_id=media_id,
        source=source,
        media_type=media_type,
        defaults={"title": metadata["title"], "image": metadata["image"]},
    )
    return item


@require_GET
def media_details(request, source, media_type, media_id, title):  # noqa: ARG001 title for URL
    """Return the details page for a media item."""
    media_metadata = services.get_media_metadata(media_type, media_id, source)
    user_medias = details.get_user_medias(
        request.user,
        media_metadata,
        media_type,
        media_id,
        source,
    )
    current_instance = user_medias[0] if user_medias else None
    title_notes.remember_titles(source, media_type, media_id, media_metadata)
    if current_instance:
        current_instance.item.refresh_from_db(fields=["alt_titles"])

    # Enrich related items with user tracking data
    if media_metadata.get("related"):
        for section_name, related_items in media_metadata["related"].items():
            if related_items:
                media_metadata["related"][section_name] = (
                    helpers.enrich_items_with_user_data(
                        request, related_items, section_name
                    )
                )

    if media_type in ["tv", "movie"]:
        watch_providers = tmdb.filter_providers(
            media_metadata.get("providers"), request.user.watch_provider_region
        )
    else:
        watch_providers = None

    work_context = _work_context(
        request.user, source, media_type, media_id, None, current_instance
    )
    if work_context:
        credit_rows.record(work_context["work"], media_metadata.get("details"))

    chosen = current_instance.item.oses if current_instance else ""
    provider = media_metadata.get("details") or {}
    # your platforms win over the provider's when they disagree
    if (
        media_type == MediaTypes.GAME.value
        and chosen
        and "platforms" in provider
        and platforms.pack(platforms.buckets(provider["platforms"] or [])) != chosen
    ):
        media_metadata["details"] = {
            **provider,
            "platforms": platforms.labels(chosen) or None,
        }

    context = {
        "media": media_metadata,
        "media_type": media_type,
        "user_medias": user_medias,
        "current_instance": current_instance,
        "anime_item": _anime_item(
            source, media_type, media_id, media_metadata, current_instance
        ),
        "watch_providers": watch_providers,
        "watch_provider_region": request.user.watch_provider_region,
        **work_context,
    }
    return render(request, "app/media_details.html", context)


@require_GET
def season_details(request, source, media_id, title, season_number):  # noqa: ARG001 For URL
    """Return the details page for a season."""
    tv_with_seasons_metadata = services.get_media_metadata(
        "tv_with_seasons",
        media_id,
        source,
        [season_number],
    )
    season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]

    user_medias = details.get_user_medias(
        request.user,
        season_metadata,
        MediaTypes.SEASON.value,
        media_id,
        source,
        season_number=season_number,
    )
    current_instance = user_medias[0] if user_medias else None

    tracked_episodes = details.get_tracked_episodes(
        request.user,
        media_id,
        source,
        season_number,
    )
    if source == Sources.MANUAL.value:
        season_metadata["episodes"] = manual.process_episodes(
            season_metadata,
            tracked_episodes,
        )
    else:
        season_metadata["episodes"] = tmdb.process_episodes(
            season_metadata,
            tracked_episodes,
        )

    # Enrich related items with user tracking data
    if season_metadata.get("related"):
        for section_name, related_items in season_metadata["related"].items():
            if related_items:
                season_metadata["related"][section_name] = (
                    helpers.enrich_items_with_user_data(
                        request,
                        related_items,
                        section_name,
                    )
                )

    context = {
        "media": season_metadata,
        "tv": tv_with_seasons_metadata,
        "media_type": MediaTypes.SEASON.value,
        "user_medias": user_medias,
        "current_instance": current_instance,
        "watch_providers": tmdb.filter_providers(
            season_metadata.get("providers"), request.user.watch_provider_region
        ),
        "watch_provider_region": request.user.watch_provider_region,
        **_work_context(
            request.user, source, MediaTypes.SEASON.value, media_id, season_number
        ),
    }
    return render(request, "app/media_details.html", context)


@require_POST
def update_media_score(request, media_type, instance_id):
    """Update the user's score for a media item."""
    media = helpers.get_owned_media_or_404(request, media_type, instance_id)

    try:  # a typed score arrives on the user's scale, a star as 0 to 10
        score = float(stored_score(request.POST)["score"])
    except (KeyError, ValueError):
        return HttpResponseBadRequest("Invalid score")
    if not 0 <= score <= 10:  # noqa: PLR2004
        return HttpResponseBadRequest("Invalid score")
    media.score = score
    media.save()
    logger.info(
        "%s score updated to %s",
        media,
        score,
    )

    return _saved(
        JsonResponse(
            {
                "success": True,
                "score": score,
            },
        )
    )


@require_POST
def sync_metadata(request, source, media_type, media_id, season_number=None):
    """Refresh the metadata for a media item."""
    try:
        item = sync.sync_metadata(media_type, media_id, source, season_number)
    except sync.ManualSyncError:
        msg = _("Manual items cannot be synced.")
        messages.error(request, msg)
        return HttpResponse(
            msg,
            status=400,
            headers={"HX-Redirect": request.POST.get("next", "/")},
        )
    except sync.RecentlySyncedError:
        msg = _("The data was recently synced, please wait a few seconds.")
        messages.error(request, msg)
        logger.warning(msg)
    else:
        if media_type != MediaTypes.SEASON.value:
            title_notes.remember_titles(
                source,
                media_type,
                media_id,
                services.get_media_metadata(media_type, media_id, source),
            )
        title = item.title
        if season_number:
            title += f" - Season {season_number}"
        msg = _("%(title)s was synced to %(source)s successfully.") % (
            {"title": title, "source": Sources(source).label}
        )
        messages.success(request, msg)

    if request.headers.get("HX-Request"):
        return HttpResponse(
            status=204,
            headers={
                "HX-Redirect": request.POST["next"],
            },
        )
    return helpers.redirect_back(request)


@require_GET
def track_modal(
    request,
    source,
    media_type,
    media_id,
    season_number=None,
):
    """Return the tracking form for a media item."""
    instance_id = request.GET.get("instance_id")
    if instance_id:
        media = BasicMedia.objects.get_media(
            request.user,
            media_type,
            instance_id,
        )
    elif request.GET.get("is_create"):
        media = None
    else:
        # no specific instance, try to find the first one
        user_medias = BasicMedia.objects.filter_media(
            request.user,
            media_id,
            media_type,
            source,
            season_number=season_number,
        )
        media = user_medias.first()
        if media:
            instance_id = media.id

    initial_data = {
        "media_id": media_id,
        "source": source,
        "media_type": media_type,
        "season_number": season_number,
        "instance_id": instance_id,
    }

    platform_names = []
    if media:
        title = media.item
        item = media.item
        if media_type == MediaTypes.GAME.value:
            initial_data["progress"] = helpers.minutes_to_hhmm(media.progress)
            if not item.oses and source == Sources.IGDB.value:
                try:
                    platform_names = services.get_media_metadata(
                        media_type, media_id, source
                    )["details"].get("platforms")
                except (services.ProviderAPIError, requests.RequestException, KeyError):
                    logger.info("No platforms for item %s", item.pk, exc_info=True)
    else:
        metadata = services.get_media_metadata(
            media_type,
            media_id,
            source,
            [season_number],
        )
        title = metadata["title"]
        item = Item.objects.filter(
            media_id=media_id,
            source=source,
            media_type=media_type,
            season_number=season_number,
        ).first()
        platform_names = (metadata.get("details") or {}).get("platforms")
        if media_type == MediaTypes.SEASON.value:
            title += f" S{season_number}"

    form = get_form_class(media_type)(
        instance=media, initial=initial_data, user=request.user
    )
    use_scale(form, request.user.rating_scale)

    return render(
        request,
        "app/components/fill_track.html",
        {
            "duplicates": entry_edit.candidates(media) if media else [],
            "extras": title_fields.context(
                request.user, item, media_type, platform_names
            ),
            "title": title,
            "form": form,
            "media": media,
            "return_url": request.GET.get("return_url", ""),
        },
    )


@require_POST
def media_save(request):
    """Save or update media data to the database."""
    media_id = request.POST["media_id"]
    source = request.POST["source"]
    media_type = request.POST["media_type"]
    season_number = request.POST.get("season_number")
    instance_id = request.POST.get("instance_id")

    if not instance_id:
        try:
            media = tracking.track_media(
                request.user,
                media_type,
                media_id,
                source,
                stored_score(request.POST),
                season_number,
            )
            title_fields.apply(request, media.item)
        except tracking.InvalidFormError as error:
            logger.warning(error.form.errors.as_json())
            helpers.form_error_messages(error.form, request)
        except tracking.AlreadyTrackedError as error:
            messages.error(
                request,
                _("%(item)s is already tracked.") % {"item": error.item},
            )
        return helpers.redirect_back(request)

    instance = helpers.get_owned_media_or_404(request, media_type, instance_id)
    data = stored_score(request.POST, instance.score)
    form = get_form_class(media_type)(data, instance=instance)
    if form.is_valid():
        tracking.note_today(form.instance, data)
        form.save()
        title_fields.apply(request, form.instance.item)
        logger.info("%s saved successfully.", form.instance)
        messages.success(request, _("Saved."))
    else:
        logger.error(form.errors.as_json())
        helpers.form_error_messages(form, request)

    return helpers.redirect_back(request)


@require_POST
def media_delete(request):
    """Delete media data from the database."""
    instance_id = request.POST["instance_id"]
    media_type = request.POST["media_type"]
    media = helpers.get_owned_media_or_404(request, media_type, instance_id)
    media.delete()
    logger.info("%s deleted successfully.", media)

    return helpers.redirect_back(request)


@require_POST
def mark_user_messages_shown(request):
    """Mark all unseen persistent messages for the user as shown."""
    message_ids = [
        int(message_id)
        for message_id in request.POST.getlist("message_ids")
        if message_id.isdigit()
    ]
    if not message_ids:
        return HttpResponse(status=204)

    UserMessage.objects.filter(
        id__in=message_ids,
        user=request.user,
        shown_at__isnull=True,
    ).update(shown_at=timezone.now())
    return HttpResponse(status=204)


@require_POST
def episode_save(request):
    """Handle the creation, deletion, and updating of episodes for a season."""
    media_id = request.POST["media_id"]
    source = request.POST["source"]
    try:
        season_number = int(request.POST["season_number"])
        episode_number = int(request.POST["episode_number"])
    except ValueError:
        return HttpResponseBadRequest(_("Invalid form data"))

    form = EpisodeForm(stored_score(request.POST))
    if not form.is_valid():
        logger.error("Form validation failed: %s", form.errors)
        return HttpResponseBadRequest(_("Invalid form data"))

    tracking.watch_episode(
        request.user,
        media_id,
        source,
        season_number,
        episode_number,
        end_date=form.cleaned_data["end_date"],
        notes=form.cleaned_data["notes"],
        score=form.cleaned_data["score"],
    )
    messages.success(request, _("Saved."))

    return helpers.redirect_back(request)


@require_http_methods(["GET", "POST"])
def create_entry(request):
    """Return the form for manually adding media items."""
    if request.method == "GET":
        media_types = MediaTypes.values
        return render(
            request,
            "app/create_entry.html",
            {
                "media_types": media_types,
                "os_choices": platforms.OS_CHOICES,
            },
        )

    try:
        media = tracking.track_manual_media(request.user, stored_score(request.POST))
    except tracking.InvalidFormError as error:
        logger.warning(error.form.errors.as_json())
        helpers.form_error_messages(error.form, request)
    except tracking.DuplicateItemError as error:
        media_name = error.item.title
        if error.item.season_number:
            media_name += " - " + _("Season %(season_number)s") % {
                "season_number": error.item.season_number
            }
        if error.item.episode_number:
            media_name += " - " + _("Episode %(episode_number)s") % {
                "episode_number": error.item.episode_number
            }
        logger.warning("%s already exists in the database.", media_name)
        messages.error(
            request,
            _("%(media_name)s already exists in the database.")
            % {"media_name": media_name},
        )
    else:
        title_fields.apply(request, media.item)
        msg = _("%(item)s added successfully.") % {"item": media.item}
        messages.success(request, msg)
        logger.info(msg)

    return redirect("create_entry")


@require_GET
def search_parent_tv(request):
    """Return the search results for parent TV shows."""
    query = request.GET.get("q", "").strip()

    if len(query) <= 1:
        return render(request, "app/components/search_parent_tv.html")

    logger.debug(
        "%s - Searching for TV shows with query: %s",
        request.user.username,
        query,
    )

    parent_tvs = TV.objects.filter(
        user=request.user,
        item__source=Sources.MANUAL.value,
        item__media_type=MediaTypes.TV.value,
        item__title__icontains=query,
    )[:5]

    return render(
        request,
        "app/components/search_parent_tv.html",
        {"results": parent_tvs, "query": query},
    )


@require_GET
def search_parent_season(request):
    """Return the search results for parent seasons."""
    query = request.GET.get("q", "").strip()

    if len(query) <= 1:
        return render(request, "app/components/search_parent_tv.html")

    logger.debug(
        "%s - Searching for seasons with query: %s",
        request.user.username,
        query,
    )

    parent_seasons = Season.objects.filter(
        user=request.user,
        item__source=Sources.MANUAL.value,
        item__media_type=MediaTypes.SEASON.value,
        item__title__icontains=query,
    )[:5]

    return render(
        request,
        "app/components/search_parent_season.html",
        {"results": parent_seasons, "query": query},
    )


@require_GET
def history_modal(
    request,
    source,
    media_type,
    media_id,
    season_number=None,
    episode_number=None,
):
    """Return the history page for a media item."""
    user_medias = BasicMedia.objects.filter_media(
        request.user,
        media_id,
        media_type,
        source,
        season_number=season_number,
        episode_number=episode_number,
    )

    total_medias = user_medias.count()
    timeline_entries = activity.work_history(request.user, user_medias, media_type)
    return render(
        request,
        "app/components/fill_history.html",
        {
            "media_type": media_type,
            "timeline": timeline_entries,
            "total_medias": total_medias,
            "return_url": request.GET.get("return_url", ""),
        },
    )


@require_POST
def clear_media_notes(request, media_type, instance_id):
    """Delete the comment (notes) of one of your tracked items."""
    if media_type not in MediaTypes.values:
        raise Http404
    model = apps.get_model(app_label="app", model_name=media_type)
    media = get_object_or_404(model, id=instance_id, user=request.user)
    media.notes = ""
    media.save(update_fields=["notes"])
    return HttpResponse()


@require_GET
def share_card(request, media_type, instance_id):
    """Render one of your tracked items as a 1:1 PNG for social media."""
    if media_type not in MediaTypes.values:
        raise Http404
    model = apps.get_model(app_label="app", model_name=media_type)
    owner = (
        {"related_season__user": request.user}
        if media_type == MediaTypes.EPISODE.value
        else {"user": request.user}
    )
    media = get_object_or_404(
        model.objects.select_related("item"), id=instance_id, **owner
    )
    return share_card_png.response(request, media)


@require_http_methods(["DELETE"])
def delete_history_record(request, media_type, history_id):
    """Delete a specific history record."""
    try:
        historical_model = apps.get_model(
            app_label="app",
            model_name=f"historical{media_type.lower()}",
        )

        # a sync or import writes entries with no author; they are yours all the
        # same when the title they describe is
        owner = "related_season__user" if media_type == "episode" else "user"
        model = apps.get_model(app_label="app", model_name=media_type.lower())
        mine = model.objects.filter(**{owner: request.user}).values("pk")
        historical_model.objects.get(
            Q(history_user=request.user) | Q(history_user=None, id__in=mine),
            history_id=history_id,
        ).delete()

        logger.info(
            "Deleted history record %s",
            str(history_id),
        )

        # Return empty 200 response - the element will be removed by HTMX
        return HttpResponse()

    except historical_model.DoesNotExist:
        logger.exception(
            "History record %s not found for user %s",
            str(history_id),
            str(request.user),
        )
        return HttpResponse(_("Record not found"), status=404)


@require_GET
def statistics(request):
    """Return the statistics page."""
    start_date, end_date = stats.parse_activity_date_range(request)

    # Get all user media data in a single operation
    user_media, media_count = stats.get_user_media(
        request.user,
        start_date,
        end_date,
    )

    # Calculate all statistics from the retrieved data
    media_type_distribution = stats.get_media_type_distribution(
        media_count,
    )
    score_distribution, top_rated = stats.get_score_distribution(user_media)
    status_distribution = stats.get_status_distribution(user_media)
    status_pie_chart_data = stats.get_status_pie_chart_data(
        status_distribution,
    )
    consumption_stats = stats.get_consumption_stats(user_media, media_count)

    total = media_count["total"]
    in_progress_count = stats.get_status_total(
        status_distribution,
        Status.IN_PROGRESS.value,
    )
    rated_percent = (
        round(score_distribution["total_scored"] / total * 100) if total else None
    )

    context = {
        "start_date": start_date,
        "end_date": end_date,
        "media_count": media_count,
        "media_type_distribution": media_type_distribution,
        "score_distribution": score_distribution,
        "top_rated": top_rated,
        "status_distribution": status_distribution,
        "status_pie_chart_data": status_pie_chart_data,
        "consumption_stats": consumption_stats,
        "in_progress_count": in_progress_count,
        "rated_percent": rated_percent,
        "episode_ratings": stats.get_episode_ratings(
            request.user, start_date, end_date
        ),
        "music": listen_stats.summary(request.user, start_date, end_date),
        "date_format_values": DateFormatChoices.values,
    }

    return render(request, "app/statistics.html", context)


@login_required
@require_GET
def journal_overview(request):
    """Return the Journal: an overview of a period, with stats from every medium."""
    period = request.GET.get("period", "month")
    context = overview.build(
        request.user, period if period in overview.KEYS else "month"
    )
    context["target_user"] = request.user
    context["goals"] = overview.goal_rows(request.user)
    return render(request, "app/journal_overview.html", context)


@require_GET
def journal(request):
    """Return the journal page: a global feed of the user's tracking activity."""
    start_date, end_date = stats.parse_activity_date_range(request)

    items_per_page = 20
    # Keyset pagination: the cursor points just past the previous page's last
    # row, so each request reads at most one page per media type regardless of
    # scroll depth (never re-scanning everything above the current page).
    cursor = history_processor.parse_journal_cursor(request)
    entries, page_rows, has_next = activity.feed(
        request.user,
        start_date,
        end_date,
        limit=items_per_page,
        cursor=cursor,
    )
    journal_days = history_processor.build_journal_days(entries, request.user)

    # Preserve the active date range when the feed paginates via HTMX.
    date_params = {
        key: request.GET[key]
        for key in ("start-date", "end-date")
        if key in request.GET
    }

    # Cursor for the next page: the last row rendered on this one.
    next_params = dict(date_params)
    if page_rows:
        last_date, last_type, last_id = page_rows[-1]
        next_params["cursor_date"] = last_date.isoformat()
        next_params["cursor_type"] = last_type
        next_params["cursor_id"] = last_id

    prev_day = request.GET.get("last_day", "")

    context = {
        "entries": entries,
        "journal_days": journal_days,
        # The previous page's last day, so a day split across pages isn't
        # relabelled; the last day on this page, forwarded to the next page.
        # Falls back to prev_day when this page rendered no days, so a day that
        # spans an all-filtered page isn't shown twice.
        "prev_day": prev_day,
        "last_day": journal_days[-1]["day_iso"] if journal_days else prev_day,
        "has_next": has_next,
        "next_query": urlencode(next_params),
        "filter_query": urlencode(date_params),
        "start_date": start_date,
        "end_date": end_date,
    }

    # The activity dashboard only appears on the full page, so skip its queries
    # on the HTMX partial requests that load additional feed pages. Soft
    # navigations (body swaps) still need the full page.
    if request.headers.get("HX-Request") and not request.headers.get(
        "X-Soft-Navigation"
    ):
        return render(request, "app/components/journal_items.html", context)

    context.update(
        {
            "activity_data": stats.get_activity_data(
                request.user,
                start_date,
                end_date,
            ),
            "activity_total": history_processor.get_journal_count(
                request.user,
                start_date,
                end_date,
            ),
            "music": listen_stats.summary(request.user, start_date, end_date, days=7),
            "date_format_values": DateFormatChoices.values,
        },
    )
    return render(request, "app/journal.html", context)


@login_not_required
@require_GET
def service_worker(_request):
    """Serve the service worker file."""
    sw_path = Path(settings.STATICFILES_DIRS[0]) / "js" / "serviceworker.js"
    with sw_path.open() as f:
        response = HttpResponse(f.read(), content_type="application/javascript")
        response["Service-Worker-Allowed"] = "/"
        return response
