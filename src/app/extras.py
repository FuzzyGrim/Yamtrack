"""Small read-only pages and feeds: to-do lists, health, RSS, widgets, arr lists."""

import random
from datetime import timedelta
from urllib.parse import urlencode

from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_not_required, login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, F, Max
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.feedgenerator import Rss201rev2Feed
from django.utils.html import escape
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
    require_safe,
)
from django_celery_results.models import TaskResult

from apikeys.auth import calendar_user
from app import formatters, public
from app.models import CHILD_TYPES, Item, MediaTypes, Sources, Status
from app.providers import services
from app.templatetags.app_tags import media_url
from catalog.models import ExternalId, Kind
from events.models import Event
from integrations import arr
from ledger import richtext, suggest
from listens import live
from listens.models import Artist, Listen, ListenSource, Outbound
from ownership.models import Entitlement, Possession
from social import access, privacy
from social.share_views import _wants

FEED_SIZE = 30
ARR_LIMIT = 200  # ponytail: each title may cost one cached provider call
FAILED_DAYS = 7


def _models(user):
    for media_type in user.get_enabled_media_types():
        if media_type not in CHILD_TYPES:
            yield media_type, apps.get_model("app", media_type)


def _page(request, title, sections, empty="Nothing here yet."):
    return render(
        request,
        "app/extras_list.html",
        {"title": title, "sections": sections, "empty": empty},
    )


def _row(media, note=""):
    return {"title": media.item.title, "url": media_url(media.item), "note": note}


@login_required
@require_safe
def on_this_day(request):
    """Show what you finished on this date in earlier years."""
    today = timezone.localdate()
    found = []
    for media_type, model in _models(request.user):
        if media_type == MediaTypes.TV.value:
            continue  # its dates come from episodes
        found += model.objects.filter(
            user=request.user,
            end_date__month=today.month,
            end_date__day=today.day,
            end_date__year__lt=today.year,
        ).select_related("item")
    # "about 2023" is kept as 1 July, which is not an anniversary
    found = [m for m in found if not getattr(m, "date_precision", "")]
    found.sort(key=lambda m: m.end_date, reverse=True)
    rows = [_row(m, str(timezone.localtime(m.end_date).year)) for m in found]
    return _page(request, "On this day", [("", rows)])


@login_required
@require_safe
def unplayed(request):
    """Games you own and have never played, best rated first."""
    owned = set(
        Possession.objects.filter(
            user=request.user, disposed_on=None, work__kind=Kind.GAME
        ).values_list("work__item_id", flat=True)
    ) | set(
        Entitlement.objects.filter(
            user=request.user,
            status=Entitlement.Status.ACTIVE,
            work__kind=Kind.GAME,
        ).values_list("work__item_id", flat=True)
    )
    model = apps.get_model("app", MediaTypes.GAME.value)
    games = (
        model.objects.filter(user=request.user, item_id__in=owned, progress=0)
        .exclude(status=Status.COMPLETED.value)
        .select_related("item")
        .order_by(F("score").desc(nulls_last=True), "item__title")
    )
    return _page(request, "Owned and unplayed", [("", [_row(g) for g in games])])


@login_required
@require_safe
def data_health(request):
    """Entries whose numbers cannot be trusted yet."""
    undated, untimed, bare, names = [], [], [], {}
    for media_type, model in _models(request.user):
        mine = model.objects.filter(user=request.user).select_related("item")
        done = mine.filter(status=Status.COMPLETED.value)
        if media_type != MediaTypes.TV.value:
            undated += [_row(m) for m in done.filter(end_date=None)]
        if media_type == MediaTypes.GAME.value:
            untimed += [_row(m) for m in done.filter(progress=0)]
        for media in mine:
            if media.item.image in ("", settings.IMG_NONE):
                bare.append(_row(media))
            key = (media_type, media.item.title.casefold())
            names.setdefault(key, {})[media.item_id] = media
    twice = [
        _row(media, media.item.get_source_display())
        for group in names.values()
        if len(group) > 1
        for media in group.values()
    ]
    return _page(
        request,
        "Data health",
        [
            ("Finished without a date", undated),
            ("Finished games without play time", untimed),
            ("Same title twice", twice),
            ("No cover", bare),
        ],
        empty="Nothing to fix.",
    )


@login_required
@require_safe
def instance_health(request):
    """Failed jobs, scrobbles given up on and when each source was last heard."""
    if not request.user.is_superuser:
        raise PermissionDenied
    since = timezone.now() - timedelta(days=FAILED_DAYS)
    failed = [
        {"title": task.task_name, "url": "", "note": f"{task.date_done:%Y-%m-%d %H:%M}"}
        for task in TaskResult.objects.filter(
            status="FAILURE", date_done__gte=since
        ).order_by("-date_done")[:50]
    ]
    stuck = [
        {"title": row["service"], "url": "", "note": f"{row['n']} not sent"}
        for row in Outbound.objects.filter(sent_at=None)
        .values("service")
        .annotate(n=Count("id"))
    ]
    heard = [
        {"title": row["source"], "url": "", "note": f"{row['last']:%Y-%m-%d %H:%M}"}
        for row in ListenSource.objects.filter(listen__user=request.user)
        .values("source")
        .annotate(last=Max("listen__listened_at"))
        .order_by("-last")
    ]
    return _page(
        request,
        "Instance health",
        [
            ("Failed jobs, last 7 days", failed),
            ("Scrobbles waiting", stuck),
            ("Last listen per source", heard),
        ],
    )


@login_required
@require_safe
def random_pick(request):
    """Open one of the suggestions, chosen at random."""
    rows = suggest.what_next(
        request.user,
        request.GET.get("kind", ""),
        owned_only=request.GET.get("owned") == "1",
        mood=request.GET.get("mood", ""),
        length=request.GET.get("length", ""),
    )
    if not rows:
        messages.info(request, "Nothing matches those filters.")
        return redirect("ml_what_next")
    pick = random.choice(rows)  # noqa: S311
    return redirect("ml_work", work_id=pick["work"].pk)


def _rss(request, title, link, items):
    feed = Rss201rev2Feed(
        title=title,
        link=request.build_absolute_uri(link),
        description=title,
        feed_url=request.build_absolute_uri(),
    )
    for item in items:
        feed.add_item(
            title=item["title"],
            link=request.build_absolute_uri(item["link"]),
            description=item["text"],
            pubdate=item["when"],
            unique_id=item["id"],
            unique_id_is_permalink=False,
        )
    return HttpResponse(feed.writeString("utf-8"), content_type=feed.content_type)


@login_not_required
@require_safe
def media_feed(request, username, media_type):
    """RSS of one media type, only what this viewer may see."""
    if media_type not in MediaTypes.values or media_type in CHILD_TYPES:
        raise Http404
    section = "game" if media_type == MediaTypes.GAME.value else "media"
    user = public._profile(request, username, section)
    rows = public._recent(user, request.user, limit=FEED_SIZE, only=media_type)
    return _rss(
        request,
        f"{user.username}: {media_type}",
        reverse("public_home", args=[user.username]),
        [
            {
                "title": f"{m.item.title} ({m.status})",
                "link": reverse("public_title", args=[user.username, m.item_id]),
                "text": richtext.redact(m.notes),
                "when": m.created_at,
                "id": f"{media_type}:{m.pk}",
            }
            for m in rows
        ],
    )


@login_not_required
@require_safe
def artist_feed(request, username, pk):
    """RSS of the listens of one artist."""
    user = public._profile(request, username, "music")
    artist = get_object_or_404(Artist, pk=pk, user=user)
    rows = privacy.public_listens(
        user,
        request.user,
        Listen.objects.filter(user=user, deleted_at=None, artist__iexact=artist.name),
    )[:FEED_SIZE]
    link = reverse("ml_artist_page", args=[user.username, artist.pk])
    return _rss(
        request,
        f"{user.username}: {artist.name}",
        link,
        [
            {
                "title": str(listen),
                "link": link,
                "text": listen.release,
                "when": listen.listened_at,
                "id": f"listen:{listen.pk}",
            }
            for listen in rows
        ],
    )


def _now(request, user):
    """Return what this viewer may know the owner is doing."""
    sections = {"music": "music", "game": "game"}
    playing = [
        i
        for i in live.items(user)
        if privacy.publishes(user, sections.get(i["kind"], "media"), request.user)
    ]
    playing = privacy.public_playing(user, request.user, playing)
    doing = public._recent(user, request.user, Status.IN_PROGRESS.value, limit=5)
    return {
        "playing": [i["title"] for i in playing if i.get("playing")],
        "in_progress": [m.item.title for m in doing],
    }


@login_not_required
@require_safe
def now_json(request, username):
    """For a dashboard or Home Assistant sensor."""
    user = public._profile(request, username, "home")
    return JsonResponse(_now(request, user))


@login_not_required
@require_safe
def currently_svg(request, username):
    """Draw the current title as an image to embed elsewhere."""
    user = public._profile(request, username, "home")
    now = _now(request, user)
    text = (now["playing"] or now["in_progress"] or ["Nothing right now"])[0]
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="360" height="56" '
        'role="img" aria-label="Currently">'
        '<rect width="360" height="56" rx="8" fill="#16181b"/>'
        '<g font-family="sans-serif" fill="#e5e7eb">'
        f'<text x="14" y="22" font-size="11" fill="#9ca3af">{escape(user.username)} '
        "is on</text>"
        f'<text x="14" y="42" font-size="15">{escape(text[:40])}</text></g></svg>'
    )
    response = HttpResponse(svg, content_type="image/svg+xml")
    response["Cache-Control"] = "max-age=60"
    return response


def _planned(user, media_type):
    model = apps.get_model("app", media_type)
    return (
        model.objects.filter(user=user, status=Status.PLANNING.value)
        .select_related("item")
        .order_by("item__title")[:ARR_LIMIT]
    )


RERATE_AFTER = timedelta(days=365)
TIERS = ((9, "S"), (8, "A"), (7, "B"), (5, "C"), (0, "D"))
TOGETHER_FRIENDS = 20


@login_required
@require_safe
def pull_list(request):
    """Comics and manga out last week or this week, for what you follow."""
    today = timezone.localdate()
    events = Event.objects.get_user_events(
        request.user, today - timedelta(days=7), today + timedelta(days=7)
    )
    wanted = (MediaTypes.COMIC.value, MediaTypes.MANGA.value)
    rows = [
        {
            "title": f"{e.item.title} #{e.content_number or ''}".rstrip(" #"),
            "url": media_url(e.item),
            "note": timezone.localtime(e.datetime).strftime("%a %d %b"),
        }
        for e in events
        if e.item.media_type in wanted
    ]
    return _page(request, "Pull list", [("", rows)], "No new chapters or issues.")


def _scored(user):
    for media_type, model in _models(user):
        if media_type in CHILD_TYPES:
            continue
        yield from model.objects.filter(user=user, score__isnull=False).select_related(
            "item"
        )


@login_required
@require_safe
def rerate(request):
    """Ratings more than a year old, to look at again; the old score is kept."""
    before = timezone.now() - RERATE_AFTER
    found = sorted(
        (m for m in _scored(request.user) if m.created_at < before),
        key=lambda m: m.created_at,
    )[:FEED_SIZE]
    rows = [
        _row(m, f"{formatters.labelled(m.score, request.user.rating_scale)}")
        for m in found
    ]
    return _page(request, "Rate again", [("", rows)], "Nothing older than a year.")


@login_required
@require_safe
def tiers(request):
    """Your ratings as a tier list."""
    groups = {name: [] for _, name in TIERS}
    for media in sorted(_scored(request.user), key=lambda m: -m.score):
        name = next(name for floor, name in TIERS if media.score >= floor)
        groups[name].append(_row(media, media.item.get_media_type_display()))
    return _page(request, "Tier list", [(k, v) for k, v in groups.items() if v])


@login_required
@require_safe
def together(request):
    """Titles you and your friends all still want."""
    mine = {w.pk: w for w in _wants(request.user, request.user)}
    friends = list(
        get_user_model().objects.filter(pk__in=access.friend_ids(request.user))[
            :TOGETHER_FRIENDS
        ]
    )
    wanted_by = {pk: [] for pk in mine}
    for friend in friends:
        for work in _wants(friend, request.user):
            if work.pk in wanted_by:
                wanted_by[work.pk].append(friend.username)
    rows = [
        {
            "title": mine[pk].title,
            "url": reverse("ml_work", args=[pk]),
            "note": ", ".join(names),
        }
        for pk, names in sorted(wanted_by.items(), key=lambda p: -len(p[1]))
        if names
    ]
    return _page(request, "What can we all watch", [("", rows)])


@login_not_required
@require_safe
def public_pick(request, username):
    """Send a visitor to one of this person's best rated titles."""
    user = public._profile(request, username, "home")
    rows = public._recent(user, request.user, limit=30, words=None)
    liked = [m for m in rows if (m.score or 0) >= TIERS[1][0]] or rows
    if not liked:
        raise Http404
    pick = random.choice(liked)  # noqa: S311
    return redirect("public_title", username, pick.item_id)


@login_required
@require_safe
def share_target(request):
    """Take a link or title shared from the phone or browser into search."""
    query = request.GET.get("title") or request.GET.get("text") or ""
    query = query.split(" - ")[0].split(" | ")[0].strip()[:100]
    params = {"media_type": request.user.last_search_type, "q": query}
    return redirect(f"{reverse('search')}?{urlencode(params)}")


@login_required
@require_safe
def scan(request):
    """Read a book's barcode, then search for it."""
    return render(request, "app/scan.html")


@login_required
@require_POST
def watched_today(request):
    """File a film as finished today, in one tap from a search result."""
    source = request.POST.get("source", "")
    media_id = request.POST.get("media_id", "")
    if source not in Sources.values or not media_id:
        raise Http404
    model = apps.get_model("app", MediaTypes.MOVIE.value)
    item = Item.objects.filter(
        source=source, media_id=media_id, media_type=MediaTypes.MOVIE.value
    ).first()
    if not item:
        data = services.get_media_metadata(MediaTypes.MOVIE.value, media_id, source)
        item = Item.objects.create(
            source=source,
            media_id=media_id,
            media_type=MediaTypes.MOVIE.value,
            title=data["title"],
            image=data["image"],
        )
    if not model.objects.filter(user=request.user, item=item).exists():
        model.objects.create(
            user=request.user,
            item=item,
            status=Status.COMPLETED.value,
            progress=1,
            end_date=timezone.now(),
        )
    return HttpResponse(status=204)


ARR_TYPES = (MediaTypes.MOVIE.value, MediaTypes.TV.value)


@login_required
@require_http_methods(["GET", "POST"])
def arr_status(request, media_type, media_id):
    """One line on the title page: where it is, and a button to request it."""
    if (
        not request.user.is_superuser
        or media_type not in ARR_TYPES
        or not media_id.isdecimal()
        or not arr.configured(media_type)
    ):
        return HttpResponse("")
    asked = None
    if request.method == "POST":
        asked = bool(settings.SEERR_URL) and arr.ask(media_type, media_id)
    tvdb = ""
    if media_type == MediaTypes.TV.value and settings.SONARR_URL:
        item = Item(media_type=media_type, media_id=media_id, source="tmdb")
        tvdb = _provider_id(item, "tvdb")
    state = arr.state(media_type, media_id, tvdb)
    context = {
        "state": state,
        "asked": asked,
        "can_ask": bool(settings.SEERR_URL) and not state.startswith("on the"),
        "media_type": media_type,
        "media_id": media_id,
    }
    return render(request, "app/components/arr_status.html", context)


def _stremio(data):
    response = JsonResponse(data)
    response["Access-Control-Allow-Origin"] = "*"
    return response


@login_not_required
@require_safe
def stremio_manifest(_request, token):
    """Describe the two catalogues to Stremio."""
    if calendar_user(token) is None:
        raise Http404
    return _stremio(
        {
            "id": "community.medialedger.planning",
            "version": "1.0.0",
            "name": "MediaLedger planning",
            "description": "What you plan to watch",
            "resources": ["catalog"],
            "types": ["movie", "series"],
            "catalogs": [
                {"type": kind, "id": "planning", "name": "Planning"}
                for kind in ("movie", "series")
            ],
        }
    )


@login_not_required
@require_safe
def stremio_catalog(_request, token, kind):
    """Return Planning titles that have an IMDb id."""
    user = calendar_user(token)
    if user is None or kind not in ("movie", "series"):
        raise Http404
    media_type = MediaTypes.MOVIE.value if kind == "movie" else MediaTypes.TV.value
    metas = []
    for media in _planned(user, media_type):
        found = _provider_id(media.item, "imdb")
        if found:
            metas.append(
                {
                    "id": found,
                    "type": kind,
                    "name": media.item.title,
                    "poster": media.item.image,
                }
            )
    return _stremio({"metas": metas})


def _provider_id(item, namespace):
    """Return the id another service knows this title by, or "" if unknown."""
    work = getattr(item, "work", None) if item.pk else None
    if work:
        known = ExternalId.objects.filter(work=work, namespace__endswith=namespace)
        if found := known.values_list("value", flat=True).first():
            return found
    try:
        data = services.get_media_metadata(item.media_type, item.media_id, item.source)
    except (services.ProviderAPIError, KeyError):
        return ""
    if namespace == "tvdb":
        return data.get("tvdb_id") or ""
    link = (data.get("external_links") or {}).get("IMDb", "")
    return link.rstrip("/").rsplit("/", 1)[-1] if link else ""


@login_not_required
@require_safe
def arr_list(_request, token, app):
    """Your Planning list in the shape Radarr and Sonarr custom lists read."""
    user = calendar_user(token)
    if user is None or app not in ("radarr", "sonarr"):
        raise Http404
    media_type, namespace = (
        (MediaTypes.MOVIE.value, "imdb")
        if app == "radarr"
        else (MediaTypes.TV.value, "tvdb")
    )
    rows = []
    for media in _planned(user, media_type):
        found = _provider_id(media.item, namespace)
        if not found:
            continue
        if app == "radarr":
            rows.append({"title": media.item.title, "imdb_id": found})
        else:
            rows.append({"TvdbId": str(found)})
    return JsonResponse(rows, safe=False)
