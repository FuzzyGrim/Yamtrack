import logging

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import F, OuterRef, Q, Subquery
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from app import helpers
from app.models import Item, MediaManager, MediaTypes
from app.providers import services
from ledger.models import SavedView
from listens.models import Track
from lists.forms import CustomListForm
from lists.models import CustomList, CustomListItem, ListSong
from social import privacy
from users.models import ListDetailSortChoices, ListSortChoices, MediaStatusChoices

logger = logging.getLogger(__name__)


@require_GET
def lists(request):
    """Return the custom list page."""
    # Get parameters from request
    search_query = request.GET.get("q", "")
    page = request.GET.get("page", 1)
    sort_by = request.user.update_preference("lists_sort", request.GET.get("sort"))

    custom_lists = CustomList.objects.get_sorted_user_lists(
        request.user,
        sort_by,
        search=search_query,
    )
    kind = request.GET.get("kind")
    if kind in CustomList.Kind.values:
        custom_lists = custom_lists.filter(kind=kind)
    else:
        kind = None

    items_per_page = 20
    paginator = Paginator(custom_lists, items_per_page)
    lists_page = paginator.get_page(page)

    # Create a form for each list
    # needs unique id for django-select2
    for i, custom_list in enumerate(lists_page, start=1):
        custom_list.form = CustomListForm(
            instance=custom_list,
            auto_id=f"id_{i}_%s",
            can_manage_collaborators=custom_list.user_can_manage_collaborators(
                request.user,
            ),
        )

    if request.headers.get("HX-Request"):
        return render(
            request,
            "lists/components/list_grid.html",
            {
                "custom_lists": lists_page,
            },
        )

    create_list_form = CustomListForm()

    return render(
        request,
        "lists/custom_lists.html",
        {
            "custom_lists": lists_page,
            "form": create_list_form,
            "current_sort": sort_by,
            "sort_choices": ListSortChoices.choices,
            "kind": kind,
            "kinds": CustomList.Kind.choices,
            # a saved view is a live filter, so it works as a smart list
            "smart_lists": SavedView.objects.filter(user=request.user),
        },
    )


def _ranked(custom_list, items):
    """Return (items, page size); a ranked list is ordered by its saved places."""
    if not custom_list.ranked:
        return items, 16
    entry = CustomListItem.objects.filter(custom_list=custom_list, item=OuterRef("pk"))
    ranked = custom_list.items.filter(pk__in=items.values("pk")).annotate(
        place=Subquery(entry.values("position")[:1]),
        number=Subquery(entry.values("list_item_id")[:1]),
    )
    # ponytail: one page up to 500, so the whole list can be dragged
    return ranked.order_by(F("place").asc(nulls_last=True), "number"), 500


@require_GET
def list_detail(request, list_id):
    """Return the detail page of a custom list."""
    custom_list = get_object_or_404(
        CustomList.objects.select_related("owner").prefetch_related("collaborators"),
        id=list_id,
    )

    if not custom_list.user_can_view(request.user):
        msg = _("List not found")
        raise Http404(msg)

    if custom_list.kind == CustomList.Kind.MUSIC:
        songs = custom_list.songs.select_related("track")
        return render(
            request,
            "lists/playlist.html",
            {
                "custom_list": custom_list,
                "songs": songs,
                "form": CustomListForm(
                    instance=custom_list,
                    can_manage_collaborators=(
                        custom_list.user_can_manage_collaborators(request.user)
                    ),
                ),
            },
        )

    # Get and process request parameters
    params = {
        "sort_by": request.user.update_preference(
            "list_detail_sort",
            request.GET.get("sort"),
        ),
        "media_type": request.GET.get("type", "all"),
        "status_filter": request.user.update_preference(
            "list_detail_status",
            request.GET.get("status"),
        ),
        "page": int(request.GET.get("page", 1)),
        "search_query": request.GET.get("q", ""),
    }

    # Build and filter base queryset
    items = custom_list.items.all()
    if params["search_query"]:
        items = items.filter(title__icontains=params["search_query"])
    if params["media_type"] != "all":
        items = items.filter(media_type=params["media_type"])

    # Get distinct media types for filtering
    media_types = items.values_list("media_type", flat=True).distinct()
    media_manager = MediaManager()
    media_by_item_id = {}

    # Filter by status if specified
    if params["status_filter"] != MediaStatusChoices.ALL:
        item_ids = items.values_list("id", flat=True)
        media_by_item_id = media_manager.fetch_media_for_items(
            media_types,
            item_ids,
            request.user,
            status_filter=params["status_filter"],
        )
        # Filter items to only those with the specified status
        items = items.filter(id__in=media_by_item_id.keys())

    # Apply sorting
    sort_mapping = {
        "date_added": ["-customlistitem__date_added"],
        "title": [
            F("title").asc(nulls_last=True),
            F("season_number").asc(nulls_first=True),
            F("episode_number").asc(nulls_first=True),
        ],
        "media_type": ["media_type"],
    }
    items = items.order_by(
        *sort_mapping.get(params["sort_by"], ["-customlistitem__date_added"]),
    )
    items, per_page = _ranked(custom_list, items)

    # Paginate
    paginator = Paginator(items, per_page)
    items_page = paginator.get_page(params["page"])

    # If no status filter was applied, fetch media objects for paginated items only
    if params["status_filter"] == MediaStatusChoices.ALL:
        media_types_in_page = {item.media_type for item in items_page}
        page_item_ids = [item.id for item in items_page]
        media_by_item_id = media_manager.fetch_media_for_items(
            media_types_in_page,
            page_item_ids,
            request.user,
        )

    # Annotate items with media objects
    for item in items_page:
        item.media = media_by_item_id.get(item.id)

    if custom_list.collaborators.all():
        privacy.list_people(custom_list, request.user, list(items_page))

    # Base context for both full and partial responses
    context = {
        "custom_list": custom_list,
        "items": items_page,
        # a filtered view cannot be reordered: hidden rows would lose their place
        "can_drag": custom_list.ranked
        and custom_list.user_can_edit(request.user)
        and not params["search_query"]
        and params["media_type"] == "all"
        and params["status_filter"] in (None, "", MediaStatusChoices.ALL),
        "has_next": items_page.has_next(),
        "next_page_number": items_page.next_page_number()
        if items_page.has_next()
        else None,
        "current_sort": params["sort_by"],
        "current_status": params["status_filter"] or MediaStatusChoices.ALL,
        "sort_choices": ListDetailSortChoices.choices,
        "status_choices": MediaStatusChoices.choices,
    }

    # Additional context for full page render. Soft-navigation body swaps (e.g.
    # after saving from an edit modal) also need the full page, not the partial.
    if not request.headers.get("HX-Request") or request.headers.get(
        "X-Soft-Navigation"
    ):
        context.update(
            {
                "form": CustomListForm(
                    instance=custom_list,
                    can_manage_collaborators=custom_list.user_can_manage_collaborators(
                        request.user,
                    ),
                ),
                "media_types": MediaTypes.values,
                "items_count": paginator.count,
                "collaborators_count": custom_list.collaborators.count() + 1,
                "share": privacy.list_form(request.user, custom_list),
            },
        )
        return render(request, "lists/list_detail.html", context)

    # HTMX partial response
    return render(request, "lists/components/media_grid.html", context)


@require_POST
def create(request):
    """Create a new custom list."""
    form = CustomListForm(request.POST, owner=request.user)
    if form.is_valid():
        custom_list = form.save()
        logger.info("%s list created successfully.", custom_list)
    else:
        logger.warning(form.errors.as_json())
        helpers.form_error_messages(form, request)
    return helpers.redirect_back(request)


@require_POST
def edit(request):
    """Edit an existing custom list."""
    list_id = request.POST.get("list_id")
    custom_list = get_object_or_404(CustomList, id=list_id)
    if custom_list.user_can_edit(request.user):
        form = CustomListForm(
            request.POST,
            instance=custom_list,
            can_manage_collaborators=custom_list.user_can_manage_collaborators(
                request.user,
            ),
        )
        if form.is_valid():
            form.save()
            logger.info("%s list edited successfully.", custom_list)
        else:
            logger.warning(form.errors.as_json())
            helpers.form_error_messages(form, request)
    else:
        messages.error(request, _("You do not have permission to edit this list."))
    return helpers.redirect_back(request)


@require_POST
def delete(request):
    """Delete a custom list."""
    list_id = request.POST.get("list_id")
    custom_list = get_object_or_404(CustomList, id=list_id)
    if custom_list.user_can_delete(request.user):
        custom_list.delete()
        logger.info("%s list deleted successfully.", custom_list)
        return redirect("lists")

    messages.error(request, _("You do not have permission to delete this list."))
    return helpers.redirect_back(request)


@require_GET
def lists_modal(
    request,
    source,
    media_type,
    media_id,
    season_number=None,
    episode_number=None,
):
    """Return the modal showing all custom lists and allowing to add to them."""
    try:
        item = Item.objects.get(
            media_id=media_id,
            source=source,
            media_type=media_type,
            season_number=season_number,
            episode_number=episode_number,
        )
    except Item.DoesNotExist:
        metadata = services.get_media_metadata(
            media_type,
            media_id,
            source,
            [season_number],
            episode_number,
        )
        item = Item.objects.create(
            media_id=media_id,
            source=source,
            media_type=media_type,
            season_number=season_number,
            episode_number=episode_number,
            title=metadata["title"],
            image=metadata["image"],
        )

    custom_lists = [
        x
        for x in CustomList.objects.get_user_lists_with_item(request.user, item)
        if getattr(x, "has_item", False) or x.accepts(item)
    ]

    return render(
        request,
        "lists/components/fill_lists.html",
        {"item": item, "custom_lists": custom_lists},
    )


@require_POST
def list_item_toggle(request):
    """Add or remove an item from a custom list."""
    item_id = request.POST["item_id"]
    custom_list_id = request.POST["custom_list_id"]

    item = get_object_or_404(Item, id=item_id)
    custom_list = get_object_or_404(
        CustomList.objects.filter(
            Q(owner=request.user) | Q(collaborators=request.user),
            id=custom_list_id,
        ).distinct(),  # To prevent duplicates, when user is owner and collaborator
    )

    if custom_list.remove_item(item):
        logger.info("%s removed from %s.", item, custom_list)
        has_item = False
    elif not custom_list.accepts(item):
        return HttpResponse(status=400)
    else:
        custom_list.add_item(item)
        logger.info("%s added to %s.", item, custom_list)
        has_item = True

    return render(
        request,
        "lists/components/list_item_button.html",
        {"custom_list": custom_list, "item": item, "has_item": has_item},
    )


@require_POST
def list_order(request, list_id):
    """Save the order of a ranked list as item ids from first to last."""
    custom_list = get_object_or_404(CustomList, id=list_id, ranked=True)
    if not custom_list.user_can_edit(request.user):
        raise Http404
    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    entries = {e.item_id: e for e in custom_list.customlistitem_set.all()}
    changed = []
    for place, item_id in enumerate(ids):
        entry = entries.get(item_id)
        if entry:
            entry.position = place
            changed.append(entry)
    CustomListItem.objects.bulk_update(changed, ["position"])
    return HttpResponse(status=204)


@require_POST
def list_song_toggle(request):
    """Add a song to a music playlist, or take it off."""
    track = get_object_or_404(Track, id=request.POST.get("track_id"), user=request.user)
    custom_list = get_object_or_404(
        CustomList.objects.filter(
            Q(owner=request.user) | Q(collaborators=request.user),
            id=request.POST.get("custom_list_id"),
            kind=CustomList.Kind.MUSIC,
        ).distinct()
    )
    removed, _details = ListSong.objects.filter(
        custom_list=custom_list, track=track
    ).delete()
    if not removed:
        ListSong.objects.create(custom_list=custom_list, track=track)
    return helpers.redirect_back(request)
