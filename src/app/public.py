"""The public side: a home, music and a machine-readable summary per user.

Everything here follows profile_private: a private profile is a 404 for anyone but
its owner. A public profile exposes only what these pages print, less the sections
and fields the owner switched off (social.privacy.publishes).
"""

import json
import logging
from itertools import chain
from urllib.parse import urlencode

import requests
from django.apps import apps
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.html import escape
from django.views.decorators.http import require_safe

from app import overview, platforms
from app.models import (
    CHILD_TYPES,
    BasicMedia,
    GameRecord,
    Item,
    MediaTypes,
    Season,
    Sources,
    Status,
)
from app.providers import services
from catalog.models import Kind
from catalog.normalize import normalize_title
from gameplay.models import GameIdentity
from gameplay.panel import shown_ranks
from listens import live
from listens import stats as listen_stats
from listens.views import _bars, cover_ids
from lists.models import CustomList
from ownership.models import Entitlement, Possession
from relations.models import Franchise
from relations.views import DONE, _mine
from social import privacy
from users.models import User

RECENT = 12
REVIEWS = 6
FAVOURITES_EACH = 4
LIBRARY_PAGE = 120

logger = logging.getLogger(__name__)


def _facts(item):
    """Synopsis, genres and year from the provider; empty when it cannot be asked."""
    if item.source == Sources.MANUAL.value:
        return {}
    number = item.season_number
    try:
        data = services.get_media_metadata(
            item.media_type,
            item.media_id,
            item.source,
            None if number is None else [number],
        )
        details = data.get("details") or {}
        released = details.get("release_date") or details.get("first_air_date")
        return {
            "synopsis": data.get("synopsis") or "",
            "genres": data.get("genres") or [],
            "year": str(released or "")[:4],
        }
    except (services.ProviderAPIError, requests.RequestException, KeyError):
        # the page stands without them
        logger.info("No facts for item %s", item.pk, exc_info=True)
        return {}


def _extras(request, user, item):
    """Seasons, holdings and franchises of a public title, as this viewer may see."""
    work = getattr(item, "work", None)
    extras = {"facts": _facts(item), "franchises": [], "holdings": [], "seasons": []}
    if work:
        extras["franchises"] = [
            m.franchise for m in work.franchises.select_related("franchise")
        ]
        if privacy.publishes(user, "holdings", request.user) and (
            work.pk not in privacy.hidden_works(user, request.user, "holding")
        ):
            forms = Possession.objects.filter(
                user=user, work=work, disposed_on=None
            ).values_list("form", flat=True)
            stores = Entitlement.objects.filter(
                user=user,
                work=work,
                hidden=False,
                status=Entitlement.Status.ACTIVE,
            ).values_list("store", flat=True)
            extras["holdings"] = sorted({*forms, *stores} - {"local"})
    if item.media_type == MediaTypes.TV.value:
        seasons = list(
            Season.objects.filter(user=user, related_tv__item=item)
            .exclude(privacy.item_q(privacy.hidden_works(user, request.user)))
            .select_related("item")
            .order_by("item__season_number")
        )
        privacy.blank_words(user, request.user, seasons)
        extras["seasons"] = seasons
    return extras


def _profile(request, username, section):
    user = get_object_or_404(User, username=username)
    if user.profile_private and request.user != user:
        raise Http404
    if not privacy.publishes(user, section, request.user):
        raise Http404
    return user


def _recent(user, viewer, status=None, limit=RECENT, only=None, words=None):
    """Return the newest tracked items across the enabled media types.

    words="new" keeps only entries with a comment; words="best" orders those by
    score instead.
    """
    order = ("-score", "-created_at") if words == "best" else ("-created_at",)
    hidden = privacy.item_q(privacy.hidden_works(user, viewer))
    rows = []
    for media_type in user.get_enabled_media_types():
        if media_type in CHILD_TYPES:
            continue
        if only and media_type != only:
            continue
        section = "game" if media_type == MediaTypes.GAME.value else "media"
        if not privacy.publishes(user, section, viewer):
            continue
        model = apps.get_model("app", media_type)
        mine = model.objects.filter(user=user)
        if media_type == MediaTypes.GAME.value:
            mine = mine.filter(hidden=False)
        mine = mine.exclude(hidden)
        if status:
            mine = mine.filter(status=status)
        if words:
            mine = mine.exclude(notes="")
        if words == "best":
            mine = mine.exclude(score=None)
        found = list(mine.select_related("item").order_by(*order)[:limit])
        BasicMedia.objects.annotate_max_progress(found, media_type)
        rows.append(found)
    key = (
        (lambda m: (m.score, m.created_at))
        if words == "best"
        else (lambda m: m.created_at)
    )
    merged = sorted(chain(*rows), key=key, reverse=True)
    merged = merged[:limit]
    privacy.blank_words(user, viewer, merged)
    if words:
        merged = [m for m in merged if m.notes]
    return merged


@login_not_required
@require_safe
def franchise(request, username, franchise_id):
    """Show a franchise with this person's progress through it."""
    user = _profile(request, username, "home")
    if not privacy.publishes(user, "media", request.user):
        raise Http404
    node = get_object_or_404(Franchise, pk=franchise_id)
    hidden = privacy.hidden_works(user, request.user)
    mine = {
        work_id: status
        for work_id, status in _mine(user).items()
        if work_id not in hidden
    }
    works = [
        member.work
        for member in node.members.select_related("work__item")
        if member.work_id not in hidden
        and (
            member.work.kind != Kind.GAME
            or privacy.publishes(user, "game", request.user)
        )
    ]
    rows = [
        {"work": work, "status": mine.get(work.pk, "")}
        for work in sorted(works, key=lambda w: w.title.casefold())
    ]
    done = sum(row["status"] in DONE for row in rows)
    context = {"target_user": user, "franchise": node, "rows": rows, "done": done}
    return render(request, "app/public_franchise.html", context)


def _spoiler(viewer, owner, item):
    """Say whether a signed in viewer may be spoiled by the owner's words."""
    if not viewer.is_authenticated or viewer == owner:
        return False
    model = apps.get_model("app", item.media_type)
    return not model.objects.filter(
        user=viewer,
        item__source=item.source,
        item__media_id=item.media_id,
        status=Status.COMPLETED.value,
    ).exists()


def _guest_link(request, owner, item_id):
    """Return the rating link for guests, for the owner only."""
    if request.user != owner:
        return ""
    from social import guest  # noqa: PLC0415 - guest builds on this module

    return guest.rating_link(request, owner, item_id)


def _favourites(user, viewer):
    """Return up to four titles per medium from the list named Favourites."""
    found = CustomList.objects.filter(owner=user, name__iexact="Favourites").first()
    if not found:
        return []
    hidden = privacy.item_q(privacy.hidden_works(user, viewer), prefix="")
    items = found.items.exclude(hidden)
    if not privacy.publishes(user, "game", viewer):
        items = items.exclude(media_type=MediaTypes.GAME.value)
    if not privacy.publishes(user, "media", viewer):
        items = items.filter(media_type=MediaTypes.GAME.value)
    allowed = set(items.values_list("id", flat=True))
    groups = {}
    for row in found.customlistitem_set.select_related("item").order_by("date_added"):
        group = groups.setdefault(row.item.media_type, [])
        if row.item_id in allowed and len(group) < FAVOURITES_EACH:
            group.append(row.item)
    return [item for group in groups.values() for item in group]


def elsewhere(user):
    """Read the profile links, one "Name https://address" or address a line."""
    links = []
    for line in user.profile_links.splitlines():
        *words, url = line.split() or [""]
        if url.startswith(("https://", "http://")):
            host = url.split("//", 1)[1].split("/", 1)[0]
            links.append((" ".join(words) or host, url))
    return links[:8]


def _header(user, viewer):
    """Bio, links and game handles for the top of the public home."""
    handles = []
    if privacy.publishes(user, "game", viewer):
        handles = sorted(
            set(
                GameIdentity.objects.filter(user=user)
                .exclude(handle="")
                .values_list("platform", "handle")
            )
        )
    return {"links": elsewhere(user), "handles": handles[:8]}


def _ranks(user, viewer, work=None):
    """Multiplayer names and ranks of every game, as far as this viewer may see."""
    if not (
        privacy.publishes(user, "game", viewer)
        and privacy.publishes(user, "holdings", viewer)
    ):
        return {}
    return shown_ranks(
        user, privacy.hidden_works(user, viewer), work.pk if work else None
    )


def _preview(request, recent):
    """Return the absolute address of the newest cover, for link previews."""
    for media in recent:
        if media.item.image != settings.IMG_NONE:
            return request.build_absolute_uri(media.item.image)
    return ""


def _music(user, viewer):
    if not privacy.publishes(user, "music", viewer):
        return {"listens": 0, "hours": 0, "artists": [], "tracks": [], "releases": []}
    qs = privacy.public_listens(
        user, viewer, listen_stats.listens(user, listen_stats.since_period("month"))
    )
    return {
        "listens": qs.count(),
        "hours": listen_stats.hours(qs),
        "artists": _bars(cover_ids(user, listen_stats.top_artists(qs, 5), "artist")),
        "tracks": _bars(cover_ids(user, listen_stats.top_tracks(qs, 5), "track")),
        "releases": _bars(cover_ids(user, listen_stats.top_releases(qs, 5), "album")),
    }


SCHEMA_TYPES = {
    "movie": "Movie",
    "tv": "TVSeries",
    "anime": "TVSeries",
    "game": "VideoGame",
    "book": "Book",
    "manga": "Book",
    "comic": "Book",
}


def _ld(user, music, recent, url):
    """Return schema.org ProfilePage JSON-LD for search engines and LLM crawlers."""
    person = {"@type": "Person", "name": user.username, "url": url}
    if privacy.publishes(user, "music"):
        person["interactionStatistic"] = {
            "@type": "InteractionCounter",
            "interactionType": "https://schema.org/ListenAction",
            "userInteractionCount": music["listens"],
        }
    return json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "ProfilePage",
            "mainEntity": person,
            "hasPart": [
                {
                    "@type": SCHEMA_TYPES.get(m.item.media_type, "CreativeWork"),
                    "name": m.item.title,
                }
                for m in recent
            ]
            + [
                {
                    "@type": "MusicRecording",
                    "name": t["track"],
                    "byArtist": {"@type": "MusicGroup", "name": t["artist"]},
                }
                for t in music["tracks"]
            ],
        }
    ).replace("</", "<\\/")


@login_not_required
@require_safe
def home(request, username):
    """Public home: playing now, recent activity, music this month and the lists."""
    user = _profile(request, username, "home")
    music = _music(user, request.user)
    recent = _recent(user, request.user)
    types = [
        t for t in user.get_enabled_media_types() if t not in ("season", "episode")
    ]
    sections = {"music": "music", "game": "game"}
    playing = [
        i
        for i in live.items(user)
        if privacy.publishes(user, sections.get(i["kind"], "media"), request.user)
    ]
    if request.user != user:
        _public_art(user, playing)
    return render(
        request,
        "app/public_home.html",
        {
            "target_user": user,
            "media_type": types[0] if types else MediaTypes.MOVIE.value,
            "playing": privacy.public_playing(user, request.user, playing),
            "show_music": privacy.publishes(user, "music", request.user),
            "preview": _preview(request, recent),
            "recent": recent,
            "in_progress": _recent(user, request.user, Status.IN_PROGRESS.value),
            "best": _recent(user, request.user, limit=3, words="best"),
            "latest_takes": _recent(user, request.user, limit=REVIEWS, words="new"),
            "favourites": _favourites(user, request.user),
            **_header(user, request.user),
            "ranks": _ranks(user, request.user),
            "owner": user,
            "music": music,
            "media_types": types,
            "ld": _ld(user, music, recent, request.build_absolute_uri()),
        },
    )


def _public_art(user, items):
    """Point now-playing art where a visitor can load it, else show the letter."""
    for item in items:
        art = item.get("art") or ""
        if art.startswith("/ml/now/art/cover/"):
            release = art.rsplit("/", 1)[-1]
            item["art"] = reverse("ml_cover", args=[user.username, release])
        elif not art.startswith(("https://", "http://")):
            item["art"] = ""


def _line(text):
    """Keep a title on one line, so it cannot forge a heading in llms.txt."""
    return " ".join(str(text).split())


@login_not_required
@require_safe
def robots_txt(request):
    """Let crawlers in to the public pages and point them at the sitemap."""
    sitemap = request.build_absolute_uri(reverse("sitemap"))
    lines = [
        "User-agent: *",
        "Allow: /u/",
        "Disallow: /ml/",
        "Disallow: /settings/",
        "Disallow: /import/",
        "Disallow: /webhook/",
        f"Sitemap: {sitemap}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


@login_not_required
@require_safe
def sitemap_xml(request):
    """List the public pages of every public profile."""
    pages = [
        ("public_home", "home"),
        ("public_journal", "journal"),
        ("public_library", "library"),
        ("public_music", "music"),
    ]
    urls = [
        request.build_absolute_uri(reverse(name, args=[user.username]))
        for user in User.objects.filter(profile_private=False, is_active=True)
        for name, section in pages
        if privacy.publishes(user, section)
        and (section != "library" or privacy.publishes(user, "holdings"))
    ]
    body = "".join(f"<url><loc>{escape(u)}</loc></url>" for u in urls)
    return HttpResponse(
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
        content_type="application/xml",
    )


@login_not_required
@require_safe
def llms_txt(request, username):
    """llms.txt for a public profile: the same data the public home prints."""
    user = _profile(request, username, "llms")
    music = _music(user, request.user)

    def shown(key):
        return privacy.publishes(user, key, request.user)

    def page(label, name):
        url = request.build_absolute_uri(reverse(name, args=[user.username]))
        return f"- [{label}]({url})"

    pages = [("Home", "home"), ("Journal", "journal"), ("Library", "library")]
    pages.append(("Music", "music"))

    lines = [
        f"# {user.username} on MediaLedger",
        "",
        "> What they watch, play, read and listen to.",
        "",
        "## Pages",
        *(
            page(label, f"public_{key}")
            for label, key in pages
            if shown(key) and (key != "library" or shown("holdings"))
        ),
        "",
        "## Recently tracked",
        *(
            f"- {_line(m.item.title)} ({m.item.media_type}, {m.status})"
            for m in _recent(user, request.user)
        ),
    ]
    if shown("music"):
        lines += [
            "",
            "## Music, last 30 days",
            f"{music['listens']} listens, {music['hours']} hours.",
            *(
                f"- {_line(t['track'])} by {_line(t['artist'])}"
                for t in music["tracks"]
            ),
        ]
    return HttpResponse(
        "\n".join(lines) + "\n", content_type="text/plain; charset=utf-8"
    )


@login_not_required
@require_safe
def journal(request, username):
    """Public Journal: the same overview, for a public profile."""
    user = _profile(request, username, "journal")
    period = request.GET.get("period", "month")
    context = overview.build(
        user,
        period if period in overview.KEYS else "month",
        off={
            key
            for key in ("game", "media", "music")
            if not privacy.publishes(user, key, request.user)
        },
        listens=lambda qs: privacy.public_listens(user, request.user, qs),
    )
    hidden = set(
        Item.objects.filter(
            privacy.item_q(privacy.hidden_works(user, request.user), prefix="")
        ).values_list("id", flat=True)
    )
    context["top_games"] = [g for g in context["top_games"] if g.item_id not in hidden]
    return render(
        request,
        "app/journal_overview.html",
        {**context, "target_user": user, "public": True},
    )


@login_not_required
@require_safe
def library(request, username):
    """Public library: what is owned, minus the entries and stores you hid."""
    user = _profile(request, username, "library")
    if not privacy.publishes(user, "holdings", request.user):
        raise Http404
    rows = (
        Entitlement.objects.filter(user=user, hidden=False)
        .exclude(work_id__in=privacy.hidden_works(user, request.user, "holding"))
        .select_related("work")
    )
    store = request.GET.get("store", "")
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    chips = sorted(
        dict(
            rows.values_list("store").annotate(n=Count("id")).order_by("store")
        ).items()
    )
    total = len(one_per_title(rows))
    if store:
        rows = rows.filter(store=store)
    if q:
        rows = rows.filter(work__title__icontains=q)
    kinds = sorted(set(rows.values_list("work__kind", flat=True)))
    if kind:
        rows = rows.filter(work__kind=kind)
    page = Paginator(one_per_title(rows), LIBRARY_PAGE).get_page(
        request.GET.get("page")
    )
    query = urlencode(
        {k: v for k, v in (("store", store), ("q", q), ("kind", kind)) if v}
    )
    return render(
        request,
        "ledger/library.html",
        {
            "rows": page.object_list,
            "page": page,
            "qs": query,
            "chips": chips,
            "total": total,
            "store": store,
            "public": True,
            "target_user": user,
            "kinds": kinds,
            "q": q,
            "mode": "",
            "kind": kind,
            "n_addons": 0,
        },
    )


def title_key(work):
    """Return what makes two entries the same title, whatever store sold them."""
    return (work.kind, normalize_title(work.title) or work.title)


def one_per_title(rows):
    """Return one entry per title, with every store that has a copy on e.stores."""
    kept = {}
    for e in rows.order_by("work__title", "id"):
        first = kept.setdefault(title_key(e.work), e)
        if first is e:
            e.store_set = set()
        first.store_set.add(e.store)
    for e in kept.values():
        e.store_list = sorted(e.store_set)
        e.stores = ", ".join(e.store_list)
    return list(kept.values())


PUBLIC_KINDS = ["playthrough", "review", "system", "account"]


@login_not_required
@require_safe
def game(request, username, item_id):
    """One public title: your status, notes and, for a game, every public record."""
    item = get_object_or_404(Item, pk=item_id)
    is_game = item.media_type == MediaTypes.GAME.value
    user = _profile(request, username, "game" if is_game else "media")
    rows = (
        apps.get_model("app", item.media_type)
        .objects.select_related("item")
        .filter(item_id=item_id)
    )
    if item.media_type == MediaTypes.EPISODE.value:
        raise Http404
    rows = rows.filter(user=user)
    if is_game and request.user != user:
        rows = rows.filter(hidden=False)
    rows = rows.exclude(privacy.item_q(privacy.hidden_works(user, request.user)))
    entries = list(rows.order_by("-created_at"))
    if not entries:
        raise Http404
    entry = entries[0]
    records = GameRecord.objects.filter(
        user=user, item_id=item_id, kind__in=PUBLIC_KINDS
    )
    if not privacy.publishes(user, "holdings", request.user):
        records = records.exclude(kind="account")
    words = privacy.hidden_works(user, request.user, "review")
    if (
        not privacy.publishes(user, "notes", request.user)
        or Item.objects.filter(privacy.item_q(words, prefix=""), pk=item_id).exists()
    ):
        records = records.none()
    privacy.blank_words(user, request.user, entries)
    extras = _extras(request, user, item)
    released = getattr(getattr(item, "work", None), "first_release_date", None)
    if released:
        extras["facts"]["year"] = str(released.year)
    oses = [
        platforms.OS_LABEL[k]
        for k in entry.item.oses.strip(",").split(",")
        if k in platforms.OS_LABEL
    ]
    ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": SCHEMA_TYPES.get(item.media_type, "CreativeWork"),
            "name": entry.item.title,
            "image": entry.item.image,
            "gamePlatform": oses,
            "author": {"@type": "Person", "name": user.username},
        }
    ).replace("</", "<\\/")
    return render(
        request,
        "app/public_game.html",
        {
            "target_user": user,
            "entry": entry,
            "entries": entries,
            "records": records,
            "oses": oses,
            "ld": ld,
            "show_dates": privacy.publishes(user, "dates", request.user),
            "media_type": item.media_type,
            "guest_link": _guest_link(request, user, item_id),
            "ranks": _ranks(user, request.user, getattr(item, "work", None))
            if is_game and getattr(item, "work", None)
            else {},
            "spoiler": _spoiler(request.user, user, item),
            **extras,
        },
    )
