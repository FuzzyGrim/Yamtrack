# ruff: noqa: E501
"""The grouped sidebar: up to three levels, built per user and page."""

from django.apps import apps
from django.urls import reverse
from django.utils.http import urlencode

from app.models import MediaTypes
from app.templatetags.app_tags import media_type_readable_plural
from catalog import facets
from catalog.views import VISUAL
from ledger import diary
from ledger.models import SavedView
from listens.models import Listen
from social import privacy
from sports.models import Event, Follow

# Where each Yamtrack media type's own list sits.
CATEGORY = {
    "movie": "watch",
    "tv": "watch",
    "season": "watch",
    "anime": "watch",
    "game": "play",
    "boardgame": "play",
    "book": "reading",
    "manga": "visual",
    "comic": "visual",
}
ICONS = {
    "watch": '<rect x="2" y="4" width="20" height="14" rx="2"/><path d="M8 21h8M12 18v3"/>',
    "play": '<rect x="2" y="7" width="20" height="11" rx="4"/><path d="M7 12h4M9 10v4M15 11h.01M17 13h.01"/>',
    "visual": '<rect x="3" y="3" width="8" height="18" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>',
    "sports": '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 0 1 0 20"/>',
    "reading": '<path d="M4 4h6a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4zM20 4h-6a3 3 0 0 0-3 3"/>',
    "listen": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "events": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "collection": '<path d="m12 2 9 5-9 5-9-5zM3 12l9 5 9-5M3 17l9 5 9-5"/>',
    "social": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
    "diary": '<path d="M12 8v4l3 2"/><circle cx="12" cy="12" r="10"/>',
}
# The order here is the default sidebar order.
LABELS = {
    "diary": "Diary and journal",
    "watch": "Watch",
    "play": "Play",
    "visual": "Visual books",
    "reading": "Reading",
    "listen": "Listen",
    "sports": "Sports",
    "events": "Events",
    "collection": "Collection",
    "social": "Friends",
}
# Menu entries of the diary group that are switched on.
SHOWN = {"journal"}
# Media categories stay expanded so a list is one click away.
ALWAYS_OPEN = {"watch", "play", "visual", "reading", "listen"}


# nav_prefs key holding where empty libraries are hidden.
EMPTY_KEY = "_empty"
EMPTY_MODES = (
    ("public", "Hide from visitors only"),
    ("hide", "Hide everywhere"),
    ("own", "Hide in my menu only"),
    ("show", "Show everything"),
)
EVENT_KINDS = {
    "events/concert": "concert",
    "events/theatre": "theatre",
    "sports/match": "match",
    "sports/race": "race",
}
# Query keys that pick one sidebar entry of a page over the page's plain entry.
FILTERS = ("type", "sport", "shelf", "kind", "audiobook")


def _matches(url, path, params):
    base, _, query = url.partition("?")
    if not query:
        if path == base:
            return not any(params.get(key) for key in FILTERS)
        return path.startswith(base + "/")
    key = query.partition("=")[0]
    return path == base and urlencode({key: params.get(key, "")}) == query


def _node(key, label, url=None, children=()):
    return {"key": key, "label": label, "url": url, "children": list(children)}


def _facet_children(key, media_type, url):
    """Return the sidebar sub-entries the facet declaration asks for."""
    return [
        _node(f"{key}/{v}", facet.sidebar.format(label), f"{url}?{facet.key}={v}")
        for facet in facets.declared(media_type)
        if facet.sidebar
        for v, label in facet.choices
    ]


def _page(key, label, route, *args):
    return _node(key, label, reverse(route, args=args))


def _type_entries(user, enabled_types):
    """Return {group key: entries} of the media types that have their own list."""
    groups = {key: [] for key in LABELS}
    for media_type in enabled_types:
        # seasons live in their show, comics under Visual books
        if media_type in {"season", "episode", "manga", "comic"}:
            continue
        group = CATEGORY.get(media_type, "collection")  # never drop a type
        key = f"{group}/{media_type}"
        url = reverse("medialist", args=[user.username, media_type])
        label = str(media_type_readable_plural(media_type))
        children = _facet_children(key, media_type, url)
        if media_type == "book":
            # audiobooks are listened to, so they sit under Listen
            children = [c for c in children if c["url"] != f"{url}?audiobook=yes"]
            groups["listen"].append(
                _node("listen/audiobooks", "Audiobooks", f"{url}?audiobook=yes")
            )
        if media_type == "tv":
            seasons = reverse("medialist", args=[user.username, "season"])
            children = [
                _node(f"{key}/show", "TV Series", url),
                _node(f"{key}/season", "TV Seasons", seasons),
            ]
        groups[group].append(_node(key, label, url, children))
    return groups


def _sport_entries(user):
    """One entry per followed sport, then the fixed kinds."""
    url = reverse("ml_events")
    sports = {}
    follows = Follow.objects.filter(user=user).exclude(sport="")
    for sport in follows.values_list("sport", flat=True):
        sports.setdefault(sport.casefold(), sport)
    return [
        _node(f"sports/sport/{key}", sport, f"{url}?{urlencode({'sport': sport})}")
        for key, sport in sorted(sports.items())
    ] + [
        _node("sports/match", "Matches", f"{url}?type=match"),
        _node("sports/race", "Races", f"{url}?type=race"),
    ]


# Sub-groups of the Collection drawer: key, label, (label, route).
DRAWERS = (
    (
        "library",
        "Library",
        (
            ("Franchises", "ml_franchises"),
            ("Lists", "lists"),
            ("Creators", "ml_creators"),
        ),
    ),
    (
        "insights",
        "Insights",
        (
            ("Catch up", "ml_catch_up"),
            ("Release radar", "ml_radar"),
            ("On this day", "on_this_day"),
            ("Pull list", "pull_list"),
            ("Scan a book", "scan"),
            ("Rate again", "rerate"),
            ("Tier list", "tiers"),
            ("Watch together", "together"),
            ("Guest ratings", "guest_ratings"),
            ("Owned and unplayed", "unplayed"),
            ("Rewind", "ml_year_rewind"),
            ("Taste", "ml_taste"),
            ("Subscriptions", "ml_subscriptions"),
            ("Cost per hour", "ml_costs"),
            ("What next", "ml_what_next"),
        ),
    ),
    (
        "tools",
        "Tools",
        (
            ("Bulk edit", "ml_bulk"),
            ("Add by identifier", "ml_lookup"),
            ("Media servers", "ml_servers"),
            ("Rip queue", "ml_rip_queue"),
            ("Who watched", "who_watched"),
            ("Duplicates", "ml_duplicates"),
            ("Review queue", "ml_review"),
            ("Data health", "data_health"),
            ("Alias rules", "ml_alias_rules"),
        ),
    ),
    (
        "advanced",
        "Advanced",
        (
            ("Instance health", "instance_health"),
            ("Parity report", "ml_parity"),
            ("Plugins", "ml_plugins"),
        ),
    ),
)
# Drawers only an administrator is offered: they are about the server, not media.
ADMIN_DRAWERS = {"advanced"}


def tree(user, enabled_types):
    """Return every sidebar node this user could see, before their own changes."""
    name = user.username
    groups = _type_entries(user, enabled_types)
    groups["watch"].append(_page("watch/videos", "Videos", "ml_videos"))
    groups["watch"].append(_page("watch/custom", "My types", "ml_custom"))
    groups["play"] += [
        _page("play/library", "Game library", "ml_library"),
        _page("play/achievements", "Achievements", "gp_achievements"),
    ]
    if {"manga", "comic"} & set(enabled_types):
        groups["visual"] += [
            _page(f"visual/{shelf}", shelf.title(), "ml_visual", shelf)
            for shelf in ("comics", "manga", "manhwa", "manhua")
        ]
    if "book" in enabled_types:
        books = reverse("medialist", args=[name, "book"])
        groups["reading"] += [
            _node(f"reading/{value}", label, f"{books}?shelf={value}")
            for value, label in facets.SHELVES
        ]
    groups["reading"] += [
        _page("reading/browse", "Browse by facet", "ml_browse"),
        _page("reading/courses", "Courses", "ml_courses"),
    ]
    groups["listen"] += [
        _page("listen/music", "Music", "ml_music", name),
        _page("listen/podcasts", "Podcasts", "ml_podcasts"),
    ]
    groups["sports"] = _sport_entries(user)
    events_url = reverse("ml_events")
    groups["events"] = [
        _node("events/all", "All events", events_url),
        _node("events/concert", "Concerts", f"{events_url}?type=concert"),
        _node("events/theatre", "Theatre", f"{events_url}?type=theatre"),
    ]
    # Wants and Diary are switched off for now. Add a name to SHOWN to bring one back.
    # A user can turn Wants back on for themselves in the list settings.
    shown = SHOWN | ({"wants"} if user.show_wants_in_menu else set())
    groups["diary"] = [
        _page(f"diary/{key}", label, route)
        for key, label, route in (
            ("wants", "Wants", "ml_wants"),
            ("diary", "Diary", "ml_diary"),
            ("journal", "Journal", "journal_overview"),
        )
        if key in shown
    ]
    groups["collection"] += [
        _node(
            f"collection/{key}",
            label,
            children=[_page(f"collection/{key}/{r}", text, r) for text, r in entries],
        )
        for key, label, entries in DRAWERS
        if user.is_superuser or key not in ADMIN_DRAWERS
    ]
    if saved := list(SavedView.objects.filter(user=user)):
        groups["collection"].append(
            _node(
                "collection/saved",
                "Saved views",
                children=[
                    _node(f"collection/saved/{view.pk}", view.name, view.url)
                    for view in saved
                ],
            )
        )
    groups["social"] = [_page("social/friends", "Friends and plans", "ml_social")]
    return [_node(key, label, children=groups[key]) for key, label in LABELS.items()]


def apply_prefs(nodes, prefs, *, keep_hidden=False):
    """Apply a user's hide, rename and reorder choices to every level."""
    out = []
    for index, node in enumerate(nodes):
        own = prefs.get(node["key"], {})
        if own.get("hidden") and not keep_hidden:
            continue
        children = apply_prefs(node["children"], prefs, keep_hidden=keep_hidden)
        out.append(
            {
                **node,
                "default": node["label"],
                "label": own.get("label") or node["label"],
                "hidden": bool(own.get("hidden")),
                "keep": bool(own.get("keep")),
                "order": own.get("order", (index + 1) * 10),
                "children": children,
            }
        )
    return sorted(out, key=lambda n: n["order"])


def flat(nodes, depth=0):
    """Yield (node, depth) for every node, parents first."""
    for node in nodes:
        yield node, depth
        yield from flat(node["children"], depth + 1)


def read_prefs(nodes, post, old):  # noqa: C901 - one branch per form field
    """Return the prefs the settings form asks for, keeping only real changes."""
    if "reset" in post:
        return {}
    positions = {}
    for level in [nodes] + [node["children"] for node, _depth in flat(nodes)]:
        for index, node in enumerate(level):
            positions[node["key"]] = (index + 1) * 10
    # keys not on screen now (a disabled type, an unfollowed sport) are kept
    prefs = dict(old or {})
    mode = post.get("empty_mode")
    if mode in dict(EMPTY_MODES):
        prefs[EMPTY_KEY] = mode
        if mode == "public":  # the default
            del prefs[EMPTY_KEY]
    for node, _depth in flat(nodes):
        key = node["key"]
        own = {} if f"show_{key}" in post else {"hidden": True}
        if f"keep_{key}" in post:
            own["keep"] = True
        label = post.get(f"label_{key}", "").strip()[:40]
        if label and label != node["label"]:
            own["label"] = label
        order = post.get(f"order_{key}", "")[:5]
        if order.isdecimal() and int(order) != positions[key]:
            own["order"] = int(order)
        if own:
            prefs[key] = own
        else:
            prefs.pop(key, None)
    return prefs


def _mark(node, path, params):
    """Set active and open on a node. Returns whether it or a child is active."""
    below = [_mark(child, path, params) for child in node["children"]]
    node["open"] = any(below)
    node["active"] = bool(node["url"]) and not node["open"]
    node["active"] = node["active"] and _matches(node["url"], path, params)
    return node["active"] or node["open"]


def _prune(nodes):
    """Drop headings whose entries are all hidden or missing."""
    for node in nodes:
        node["children"] = _prune(node["children"])
    return [n for n in nodes if n["url"] or n["children"]]


def has_items(user, media_type, query=None):
    """Return True when the user tracks at least one title of this type."""
    rows = apps.get_model("app", media_type).objects.filter(user=user)
    return (rows.filter(query) if query else rows).exists()


def hides_empty(user, where):
    """Return True when empty libraries leave this menu: "own" or "public"."""
    mode = (user.nav_prefs or {}).get(EMPTY_KEY, "public")
    return mode in ("hide", where)


def keeps(user, key):
    """Return True when the user wants this entry even while it is empty."""
    return bool((user.nav_prefs or {}).get(key, {}).get("keep"))


def offers_list(user, media_type):
    """Return True when visitors should be offered this list."""
    if not hides_empty(user, "public"):
        return True
    key = f"{CATEGORY.get(media_type, 'collection')}/{media_type}"
    return keeps(user, key) or has_items(user, media_type)


def _visual_filled(user, shelf):
    origins = VISUAL[shelf][1]
    return any(
        has_items(user, t, facets.origin_q(t, origins)) for t in ("manga", "comic")
    )


def _filled(user, key):  # noqa: C901, PLR0911, PLR0912 - one per kind of library
    """Return False for a library entry that would open an empty page."""
    group, _, rest = key.partition("/")
    name, _, value = rest.partition("/")
    if not rest:
        return True
    if group == "visual":
        return _visual_filled(user, name)
    if group == "reading" and name in dict(facets.SHELVES):
        return has_items(user, "book", facets.shelf_q(name))
    if key == "listen/music":
        return Listen.objects.filter(user=user).exists()
    if key == "listen/audiobooks":
        return has_items(user, "book", facets.declared("book")[-1].query("yes"))
    if key == "listen/podcasts":
        return bool(diary.podcasts(user))
    if key == "watch/videos":
        return bool(diary.videos(user))
    if key == "watch/tv/season":
        return has_items(user, "season")
    if key == "watch/tv/show":
        return has_items(user, "tv")
    if key in EVENT_KINDS:
        return Event.objects.filter(type=EVENT_KINDS[key]).exists()
    if name in MediaTypes.values and CATEGORY.get(name) == group:
        if not value:
            return has_items(user, name)
        for facet in facets.declared(name):
            if value in dict(facet.choices):
                return has_items(user, name, facet.query(value))
    return True


def drop_empty(user, nodes):
    """Take empty libraries out of the menu."""
    return [
        {**node, "children": drop_empty(user, node["children"])}
        for node in nodes
        if keeps(user, node["key"]) or _filled(user, node["key"])
    ]


def build(user, path, enabled_types, params=None):
    """Return the ordered groups the sidebar renders."""
    out = []
    nodes = apply_prefs(tree(user, enabled_types), user.nav_prefs or {})
    if hides_empty(user, "own"):
        nodes = drop_empty(user, nodes)
    for group in _prune(nodes):
        _mark(group, path, params or {})
        group["icon"] = ICONS[group["key"]]
        group["open"] = group["open"] or group["key"] in ALWAYS_OPEN
        out.append(group)
    return out


def _public_url(owner, node):
    """Return the page a visitor gets for this entry, or None when there is none."""
    name, key = owner.username, node["key"]

    def shown(*sections):
        return all(privacy.publishes(owner, s) for s in sections)

    pages = {
        "diary/journal": ("public_journal", ("journal",)),
        "play/library": ("public_library", ("library", "holdings")),
        "listen/music": ("ml_music", ("music",)),
    }
    if key in pages:
        route, sections = pages[key]
        return reverse(route, args=[name]) if shown(*sections) else None
    if key.startswith("visual/"):
        return _public_shelf(owner, key.partition("/")[2])
    if key.startswith("watch/tv/"):  # seasons live under their show
        return None
    prefix = f"/{name}/"
    url = node["url"] or ""
    if not url.startswith(reverse("medialist", args=[name, "tv"])[: -len("tv")]):
        return None
    media_type = url.partition("?")[0].removeprefix(prefix).rsplit("/", 1)[-1]
    return url if shown("game" if media_type == "game" else "media") else None


def _public_shelf(owner, shelf):
    """Point a Visual books shelf at the public list that holds its titles."""
    if not privacy.publishes(owner, "media"):
        return None
    origins = VISUAL[shelf][1]
    order = ("comic", "manga") if shelf == "comics" else ("manga", "comic")
    for media_type in order:
        if has_items(owner, media_type, facets.origin_q(media_type, origins)):
            url = reverse("medialist", args=[owner.username, media_type])
            return url if shelf in {"comics", "manga"} else f"{url}?origin={shelf}"
    return None


def _as_public(owner, nodes):
    return [
        {
            **node,
            "url": _public_url(owner, node),
            "children": _as_public(owner, node["children"]),
        }
        for node in nodes
    ]


def build_public(owner, path, params=None):
    """Return the owner's sidebar as a visitor sees it: same order, pages only."""
    types = owner.get_enabled_media_types()
    nodes = apply_prefs(tree(owner, types), owner.nav_prefs or {})
    if hides_empty(owner, "public"):
        nodes = drop_empty(owner, nodes)
    out = []
    for group in _prune(_as_public(owner, nodes)):
        _mark(group, path, params or {})
        group["icon"] = ICONS[group["key"]]
        group["open"] = group["open"] or group["key"] in ALWAYS_OPEN
        out.append(group)
    return out
