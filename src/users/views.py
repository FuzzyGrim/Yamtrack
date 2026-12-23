import logging
import re
from urllib.parse import urlsplit

import apprise
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve
from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_celery_beat.models import PeriodicTask

from app import config
from app.models import CHILD_TYPES, Item, MediaTypes, Status
from app.providers import tmdb
from config import diagnostics
from ledger import navigation
from listens.models import Note, Take
from social import privacy
from users import preferences as preferences_registry
from users import stylesheet
from users.forms import (
    CatchUpForm,
    NotificationSettingsForm,
    PasswordChangeForm,
    UserUpdateForm,
)
from users.models import (
    WATCH_PROVIDER_REGION_UNSET,
    CardFontChoices,
    DateFormatChoices,
    QuickWatchDateChoices,
    RatingScaleChoices,
    ThemeChoices,
    TimeFormatChoices,
    TimeUnitChoices,
    WeekStartDayChoices,
    WhoWatchedChoices,
)

logger = logging.getLogger(__name__)


@require_http_methods(["GET", "POST"])
def account(request):
    """Update the user's account and import/export data."""
    user_form = UserUpdateForm(instance=request.user)
    password_form = PasswordChangeForm(user=request.user)

    if request.method == "POST":
        # Handle username update
        if "username" in request.POST:
            user_form = UserUpdateForm(request.POST, instance=request.user)

            if user_form.is_valid():
                user_form.save()
                messages.success(request, _("Your profile has been updated!"))
                logger.info(
                    "Successful profile change for user: %s",
                    request.user.username,
                )
                return redirect("account")
            logger.warning(
                "Failed profile change for user: %s - %s",
                request.user.username,
                list(user_form.errors.keys()),
            )

        # Handle password update
        elif any(
            key in request.POST
            for key in ["old_password", "new_password1", "new_password2"]
        ):
            password_form = PasswordChangeForm(user=request.user, data=request.POST)

            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(
                    request,
                    user,
                )
                messages.success(request, _("Your password has been updated!"))
                logger.info(
                    "Successful password change for user: %s",
                    request.user.username,
                )
                return redirect("account")
            logger.warning(
                "Failed password change for user: %s - %s",
                request.user.username,
                list(password_form.errors.keys()),
            )

    context = {
        "user_form": user_form,
        "password_form": password_form,
        "themes": ThemeChoices.choices,
        "css_presets": stylesheet.PRESETS,
        "rating_scales": RatingScaleChoices.choices,
        "sub_accounts": request.user.sub_accounts.order_by("username"),
        "switched": bool(request.session.get("main_account_id")),
    }

    return render(request, "users/account.html", context)


@require_http_methods(["GET", "POST"])
def notifications(request):
    """Render the notifications settings page."""
    if request.method == "POST":
        form = NotificationSettingsForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, _("Notification settings updated successfully!"))
        else:
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, f"{error}")

        return redirect("notifications")

    form = NotificationSettingsForm(instance=request.user)

    return render(
        request,
        "users/notifications.html",
        {
            "form": form,
            "catch_up_form": CatchUpForm(instance=request.user),
        },
    )


@require_GET
def search_items(request):
    """Search for items to exclude from notifications."""
    query = request.GET.get("q", "").strip()

    if not query or len(query) <= 1:
        return render(
            request,
            "users/components/search_results.html",
        )

    # Search for items that match the query
    items = (
        Item.objects.filter(
            Q(title__icontains=query),
        )
        .exclude(
            id__in=request.user.notification_excluded_items.values_list(
                "id",
                flat=True,
            ),
        )
        .distinct()[:10]
    )

    return render(
        request,
        "users/components/search_results.html",
        {"items": items, "query": query},
    )


@require_POST
def exclude_item(request):
    """Exclude an item from notifications."""
    item_id = request.POST["item_id"]
    item = get_object_or_404(Item, id=item_id)
    request.user.notification_excluded_items.add(item)

    # Return the updated excluded items list
    excluded_items = request.user.notification_excluded_items.all()

    return render(
        request,
        "users/components/excluded_items.html",
        {"excluded_items": excluded_items},
    )


@require_POST
def include_item(request):
    """Remove an item from the exclusion list."""
    item_id = request.POST["item_id"]
    item = get_object_or_404(Item, id=item_id)
    request.user.notification_excluded_items.remove(item)

    # Return the updated excluded items list
    excluded_items = request.user.notification_excluded_items.all()

    return render(
        request,
        "users/components/excluded_items.html",
        {"excluded_items": excluded_items},
    )


@require_GET
def test_notification(request):
    """Send a test notification to the user."""
    try:
        # Create Apprise instance
        apobj = apprise.Apprise()

        # Add all notification URLs
        notification_urls = [
            url.strip()
            for url in request.user.notification_urls.splitlines()
            if url.strip()
        ]
        if not notification_urls:
            messages.error(request, _("No notification URLs configured."))
            return redirect("notifications")

        for url in notification_urls:
            apobj.add(url)

        # Send test notification
        result = apobj.notify(
            title=_("MediaLedger Test Notification"),
            body=_(
                "This is a test notification from MediaLedger. "
                "If you're seeing this, your notifications are working correctly!"
            ),
        )

        if result:
            messages.success(request, _("Test notification sent successfully!"))
        else:
            messages.error(request, _("Failed to send test notification."))
    except Exception:
        logger.exception("Error sending notification")

    return redirect("notifications")


def _source_choices(user):
    """Return (media type, label, choices) for types with more than one source."""
    rows = []
    for media_type in MediaTypes.values:
        if media_type in CHILD_TYPES:
            continue
        sources = config.get_sources(media_type)
        if len(sources) < 2:  # noqa: PLR2004
            continue
        chosen = user.default_sources.get(media_type, "")
        choices = [(s.value, s.label, s.value == chosen) for s in sources]
        then = None
        if len(sources) > 2:  # noqa: PLR2004  (with two, the other one is next)
            second = user.default_sources.get(f"{media_type}_then", "")
            then = [(s.value, s.label, s.value == second) for s in sources]
        rows.append((media_type, MediaTypes(media_type).label, choices, then))
    return rows


@require_http_methods(["GET", "POST"])
def preferences(request):
    """Render the preferences settings page."""
    # seasons follow their show and episodes follow their season
    media_types = [value for value in MediaTypes.values if value not in CHILD_TYPES]
    watch_provider_regions = tmdb.watch_provider_regions()

    if request.method == "GET":
        return render(
            request,
            "users/preferences.html",
            {
                "media_types": media_types,
                "goal_rows": [(t, request.user.goals.get(t, "")) for t in media_types],
                "media_groups": [
                    (label, [t for t in media_types if navigation.CATEGORY[t] == key])
                    for key, label in navigation.LABELS.items()
                    if key in navigation.CATEGORY.values()
                ],
                "quick_watch_date_choices": QuickWatchDateChoices.choices,
                "date_format_choices": DateFormatChoices.choices,
                "time_format_choices": TimeFormatChoices.choices,
                "week_start_day_choices": WeekStartDayChoices.choices,
                "time_unit_choices": TimeUnitChoices.choices,
                "card_font_choices": CardFontChoices.choices,
                "watch_provider_choices": watch_provider_regions,
                "source_choices": _source_choices(request.user),
            },
        )

    # Prevent demo users from updating preferences
    if request.user.is_demo:
        messages.error(request, _("This section is view-only for demo accounts."))
        return redirect("preferences")

    # Process form submission
    preferences_registry.apply(request.user, request.POST)
    language = request.POST.get("language")
    if language in dict(settings.LANGUAGES):
        request.user.language = language

    media_types_checked = request.POST.getlist("media_types_checkboxes")

    provider_region = request.POST.get("watch_provider_region", "")
    if len(watch_provider_regions) > 1:  # keep it while TMDB cannot be reached
        if provider_region in [region[0] for region in watch_provider_regions]:
            request.user.watch_provider_region = provider_region
        else:
            request.user.watch_provider_region = WATCH_PROVIDER_REGION_UNSET

    # Update user preferences for each media type
    for media_type in media_types:
        setattr(
            request.user,
            f"{media_type}_enabled",
            media_type in media_types_checked,
        )
    request.user.season_enabled = MediaTypes.TV.value in media_types_checked

    chosen = {}
    for media_type, _label, _choices, then in _source_choices(request.user):
        chosen[media_type] = request.POST.get(f"source_{media_type}", "")
        if then:
            chosen[f"{media_type}_then"] = request.POST.get(f"then_{media_type}", "")
    request.user.default_sources = {k: v for k, v in chosen.items() if v}

    # Save changes and redirect
    request.user.save()
    translation.activate(request.user.language)
    messages.success(request, _("Settings updated."))

    return redirect("preferences")


@require_GET
def integrations(request):
    """Render the integrations settings page."""
    return render(request, "users/integrations.html")


@require_GET
def import_data(request):
    """Render the import data settings page."""
    import_tasks = request.user.get_import_tasks()
    return render(request, "users/import_data.html", {"import_tasks": import_tasks})


@require_http_methods(["GET", "POST"])
def public_pages(request):
    """Choose which public sections and fields strangers may see."""
    user = request.user
    if request.method == "POST":
        if user.is_demo:
            messages.error(request, _("This section is view-only for demo accounts."))
        elif "publish_all" in request.POST:
            count = Take.objects.filter(user=user).update(visibility="public")
            count += Note.objects.filter(user=user).update(visibility="public")
            messages.success(
                request,
                _("%(count)s music comments made public.") % {"count": count},
            )
        else:
            shown = request.POST.getlist("show")
            user.public_off = [k for k in privacy.PUBLIC_KEYS if k not in shown]
            user.commentary_public = "commentary_public" in request.POST
            user.bio = request.POST.get("bio", "").strip()[:300]
            user.profile_links = request.POST.get("profile_links", "")[:1000]
            user.save(
                update_fields=[
                    "public_off",
                    "commentary_public",
                    "bio",
                    "profile_links",
                ]
            )
            messages.success(request, _("Settings updated."))
        return redirect("public_pages")

    return render(
        request,
        "users/public_pages.html",
        {
            "groups": [
                (_("Pages"), privacy.PUBLIC_SECTIONS),
                (_("Details"), privacy.PUBLIC_FIELDS),
            ],
        },
    )


@require_GET
def export_data(request):
    """Render the export data settings page."""
    return render(request, "users/export_data.html")


@require_http_methods(["GET", "POST"])
def nav_settings(request):
    """Hide, rename and reorder the sidebar groups and entries."""
    user = request.user
    nodes = navigation.tree(user, user.get_enabled_media_types())
    if request.method == "POST":
        if user.is_demo:
            messages.error(request, _("This section is view-only for demo accounts."))
        elif request.POST.get("preset") in preferences_registry.PRESETS:
            preferences_registry.apply_preset(user, request.POST["preset"])
            messages.success(request, _("Settings updated."))
        else:
            user.nav_prefs = navigation.read_prefs(nodes, request.POST, user.nav_prefs)
            user.save(update_fields=["nav_prefs"])
            messages.success(request, _("Settings updated."))
        return redirect("nav_settings")
    shown = navigation.apply_prefs(nodes, user.nav_prefs, keep_hidden=True)
    context = {
        "rows": list(navigation.flat(shown)),
        "empty_modes": navigation.EMPTY_MODES,
        "empty_mode": (user.nav_prefs or {}).get(navigation.EMPTY_KEY, "public"),
    }
    return render(request, "users/nav_settings.html", context)


@require_http_methods(["GET", "POST"])
def list_settings(request):
    """Choose what list pages hide, globally or per media type."""
    user = request.user
    media_types = user.get_enabled_media_types()

    if request.method == "POST":
        if user.is_demo:
            messages.error(request, _("This section is view-only for demo accounts."))
            return redirect("list_settings")
        hidden = dict(user.hidden_statuses)
        valid = set(Status.values)
        hidden["*"] = [s for s in request.POST.getlist("hide_all") if s in valid]
        for media_type in media_types:
            if f"own_{media_type}" in request.POST:
                hidden[media_type] = [
                    s for s in request.POST.getlist(f"hide_{media_type}") if s in valid
                ]
            else:
                hidden.pop(media_type, None)
        user.hidden_statuses = hidden
        offered = dict(user.offered_statuses)
        for media_type in media_types:
            posted = request.POST.getlist(f"offer_{media_type}")
            picked = [s for s in posted if s in valid]
            default = [value for value, _label in config.statuses_for(media_type)]
            if picked and set(picked) != set(default):
                offered[media_type] = picked
            else:
                offered.pop(media_type, None)
        user.offered_statuses = offered
        user.show_wants_in_menu = "show_wants_in_menu" in request.POST
        user.hide_guessed_addons = "hide_guessed_addons" in request.POST
        user.save(
            update_fields=[
                "hidden_statuses",
                "offered_statuses",
                "show_wants_in_menu",
                "hide_guessed_addons",
            ]
        )
        messages.success(request, _("Settings updated."))
        return redirect("list_settings")

    return render(
        request,
        "users/list_settings.html",
        {
            "all_statuses": Status.choices,
            "hidden_all": user.hidden_statuses.get("*", []),
            "types": [
                {
                    "value": media_type,
                    "label": MediaTypes(media_type).label,
                    "own": media_type in user.hidden_statuses,
                    "hidden": user.hidden_statuses.get(media_type, []),
                    "statuses": config.statuses_for(media_type, user),
                    "offerable": [
                        (value, label)
                        for value, label in config.status_labels(media_type).items()
                        # holdings, not statuses
                        if value not in (Status.OWNED, Status.AVAILABLE)
                    ],
                    "offered": [
                        value for value, _l in config.statuses_for(media_type, user)
                    ],
                }
                for media_type in media_types
            ],
        },
    )


@require_POST
def catch_up_settings(request):
    """Save the weekly catch-up digest choices."""
    form = CatchUpForm(request.POST, instance=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, _("Catch-up digest updated."))
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, f"{error}")
    return redirect("notifications")


@require_GET
def advanced(request):
    """Render the advanced settings page."""
    return render(request, "users/advanced.html", {"report": diagnostics.report()})


@require_GET
def problem_report(_request):
    """Download the report shown on the advanced page."""
    response = HttpResponse(diagnostics.report(), content_type="text/plain")
    response["Content-Disposition"] = 'attachment; filename="medialedger-report.txt"'
    return response


@require_POST
def client_error(request):
    """Note a script error from a browser: its kind and place, nothing it held."""
    name = request.POST.get("name", "")
    file = request.POST.get("file", "")
    line = request.POST.get("line", "")
    try:
        page = resolve(urlsplit(request.headers.get("referer", "")).path).route
    except Resolver404:
        page = "?"
    if (
        re.fullmatch(r"[A-Za-z]{0,30}Error", name)
        and re.fullmatch(r"(/static/[\w./-]{1,80})?", file)
        and line.isdigit()
    ):
        where = file or "page script"
        logger.warning(
            "Browser error",
            extra={"report": f"Browser {name} at {where}:{line[:7]} on /{page}"},
        )
    return HttpResponse(status=204)


@require_GET
def about(request):
    """Render the about page."""
    return render(request, "users/about.html", {"version": settings.VERSION})


@require_POST
def delete_import_schedule(request):
    """Delete an import schedule."""
    task_name = request.POST.get("task_name")
    try:
        task = PeriodicTask.objects.get(
            name=task_name,
            kwargs__contains=f'"user_id": {request.user.id}',
        )
        task.delete()
        messages.success(request, _("Import schedule deleted."))
    except PeriodicTask.DoesNotExist:
        messages.error(request, _("Import schedule not found."))
    return redirect("import_data")


@require_POST
def regenerate_token(request):
    """Regenerate the token for the user."""
    while True:
        try:
            request.user.regenerate_token()
            messages.success(request, _("Token regenerated successfully."))
            break
        except IntegrityError:
            continue
    return redirect("integrations")


@require_POST
def update_plex_usernames(request):
    """Update the Plex usernames for the user."""
    usernames = request.POST.get("plex_usernames", "")

    username_list = [u.strip() for u in usernames.split(",") if u.strip()]

    seen = set()
    deduplicated_usernames = [
        u for u in username_list if not (u in seen or seen.add(u))
    ]

    # Reconstruct with comma-space separation
    cleaned_usernames = ", ".join(deduplicated_usernames)

    if cleaned_usernames != request.user.plex_usernames:
        request.user.plex_usernames = cleaned_usernames
        request.user.save(update_fields=["plex_usernames"])
        messages.success(request, _("Plex usernames updated successfully"))

    return redirect("integrations")


@require_POST
def update_jellyfin_webhook_events(request):
    """Update optional Jellyfin webhook event handling for the user."""
    request.user.jellyfin_mark_played_enabled = (
        "jellyfin_mark_played_enabled" in request.POST
    )
    request.user.jellyfin_mark_unplayed_enabled = (
        "jellyfin_mark_unplayed_enabled" in request.POST
    )
    who = request.POST.get("jellyfin_who_watched", "")
    if who in WhoWatchedChoices.values:
        request.user.jellyfin_who_watched = who
    request.user.save(
        update_fields=[
            "jellyfin_mark_played_enabled",
            "jellyfin_mark_unplayed_enabled",
            "jellyfin_who_watched",
        ],
    )
    messages.success(request, _("Jellyfin webhook settings updated successfully"))

    return redirect("integrations")


@require_POST
def clear_search_cache(request):
    """Clear all cached search entries."""
    deleted = cache.delete_pattern("search_*")

    messages.success(
        request,
        ngettext(
            "Successfully cleared %(count)d search entry",
            "Successfully cleared %(count)d search entries",
            deleted,
        )
        % {"count": deleted},
    )
    logger.info(
        "Successfully cleared %s search entries",
        deleted,
    )

    return redirect("advanced")
