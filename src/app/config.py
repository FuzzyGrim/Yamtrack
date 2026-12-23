from django.apps import apps
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import pgettext_lazy

from app.models import MediaTypes, Sources, Status

# --- Color Constants ---
COLORS = {
    "emerald": {
        "text": "text-emerald-400",
        "background": "bg-emerald-400",
        "background_strong": "bg-emerald-500",
        "button": "bg-emerald-600 hover:bg-emerald-700",
        "hex": "#10b981",
    },
    "purple": {
        "text": "text-purple-400",
        "background": "bg-purple-400",
        "background_strong": "bg-purple-500",
        "button": "bg-purple-600 hover:bg-purple-700",
        "hex": "#a855f7",
    },
    "indigo": {
        "text": "text-indigo-400",
        "background": "bg-indigo-400",
        "background_strong": "bg-indigo-500",
        "button": "bg-indigo-600 hover:bg-indigo-700",
        "hex": "#6366f1",
    },
    "orange": {
        "text": "text-orange-400",
        "background": "bg-orange-400",
        "background_strong": "bg-orange-500",
        "button": "bg-orange-600/90 hover:bg-orange-700",
        "hex": "#f97316",
    },
    "blue": {
        "text": "text-blue-400",
        "background": "bg-blue-400",
        "background_strong": "bg-blue-500",
        "button": "bg-blue-600 hover:bg-blue-700",
        "hex": "#3b82f6",
    },
    "red": {
        "text": "text-red-400",
        "background": "bg-red-400",
        "background_strong": "bg-red-500",
        "button": "bg-red-600/90 hover:bg-red-700",
        "hex": "#ef4444",
    },
    "yellow": {
        "text": "text-yellow-400",
        "background": "bg-yellow-400",
        "background_strong": "bg-yellow-500",
        "button": "bg-yellow-600 hover:bg-yellow-700",
        "hex": "#eab308",
    },
    "fuchsia": {
        "text": "text-fuchsia-400",
        "background": "bg-fuchsia-400",
        "background_strong": "bg-fuchsia-500",
        "button": "bg-fuchsia-600 hover:bg-fuchsia-700",
        "hex": "#d946ef",
    },
    "cyan": {
        "text": "text-cyan-400",
        "background": "bg-cyan-400",
        "background_strong": "bg-cyan-500",
        "button": "bg-cyan-600 hover:bg-cyan-700",
        "hex": "#06b6d4",
    },
    "lime": {
        "text": "text-lime-400",
        "background": "bg-lime-400",
        "background_strong": "bg-lime-500",
        "button": "bg-lime-600 hover:bg-lime-700",
        "hex": "#84cc16",
    },
    "sky": {
        "text": "text-sky-400",
        "background": "bg-sky-400",
        "background_strong": "bg-sky-500",
        "button": "bg-sky-600 hover:bg-sky-700",
        "hex": "#87ceeb",
    },
}

# --- Central Configuration Dictionary ---
# "activity" (watch, read or play) picks the history phrases for a media type.
MEDIA_TYPE_CONFIG = {
    MediaTypes.TV.value: {
        "sources": [Sources.TMDB],
        "default_source": Sources.TMDB,
        "sample_query": "Breaking Bad",
        "unicode_icon": "📺",
        "verb": {
            "present": pgettext_lazy("tv tracking verb present", "watch"),
            "past": pgettext_lazy("tv tracking verb past", "watched"),
        },
        "activity": "watch",
        "text_color": COLORS["emerald"]["text"],
        "stats_color": COLORS["emerald"]["hex"],
        "svg_icon": """
            <rect width="20" height="15" x="2" y="7" rx="2" ry="2"/>
            <polyline points="17 2 12 7 7 2"/>""",
    },
    MediaTypes.SEASON.value: {
        "sources": [Sources.TMDB],
        "default_source": Sources.TMDB,
        "unicode_icon": "📺",
        "verb": {
            "present": pgettext_lazy("season tracking verb present", "watch"),
            "past": pgettext_lazy("season tracking verb past", "watched"),
        },
        "activity": "watch",
        "text_color": COLORS["purple"]["text"],
        "stats_color": COLORS["purple"]["hex"],
        "svg_icon": """
            <path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0
            1.83l8.58 3.91 a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>
            <path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>
            <path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>""",
        "unit": {
            # Translators: Short label for the episode progress unit.
            "short": pgettext_lazy("season progress unit short", "E"),
            "singular": pgettext_lazy("season progress unit singular", "Episode"),
            "plural": pgettext_lazy("season progress unit plural", "Episodes"),
        },
    },
    MediaTypes.EPISODE.value: {
        "sources": [Sources.TMDB],
        "default_source": Sources.TMDB,
        "unicode_icon": "📺",
        "verb": {
            "present": pgettext_lazy("episode tracking verb present", "watch"),
            "past": pgettext_lazy("episode tracking verb past", "watched"),
        },
        "activity": "watch",
        "text_color": COLORS["indigo"]["text"],
        "stats_color": COLORS["indigo"]["hex"],
        "svg_icon": """<polygon points="6 3 20 12 6 21 6 3"/>""",
    },
    MediaTypes.MOVIE.value: {
        "sources": [Sources.TMDB],
        "default_source": Sources.TMDB,
        "sample_query": "The Shawshank Redemption",
        "unicode_icon": "🎬",
        "verb": {
            "present": pgettext_lazy("movie tracking verb present", "watch"),
            "past": pgettext_lazy("movie tracking verb past", "watched"),
        },
        "activity": "watch",
        "text_color": COLORS["orange"]["text"],
        "stats_color": COLORS["orange"]["hex"],
        "svg_icon": """
            <rect width="18" height="18" x="3" y="3" rx="2"/>
            <path d="M7 3v18"/>
            <path d="M3 7.5h4"/>
            <path d="M3 12h18"/>
            <path d="M3 16.5h4"/>
            <path d="M17 3v18"/>
            <path d="M17 7.5h4"/>
            <path d="M17 16.5h4"/>""",
        "date_key": "release_date",
    },
    MediaTypes.ANIME.value: {
        "sources": [Sources.MAL, Sources.ANILIST],
        "default_source": Sources.MAL,
        "sample_query": "Perfect Blue",
        "unicode_icon": "🎭",
        "verb": {
            "present": pgettext_lazy("anime tracking verb present", "watch"),
            "past": pgettext_lazy("anime tracking verb past", "watched"),
        },
        "activity": "watch",
        "text_color": COLORS["blue"]["text"],
        "stats_color": COLORS["blue"]["hex"],
        "svg_icon": """
            <circle cx="12" cy="12" r="10"/>
            <polygon points="10 8 16 12 10 16 10 8"/>""",
        "unit": {
            # Translators: Short label for the episode progress unit.
            "short": pgettext_lazy("anime progress unit short", "E"),
            "singular": pgettext_lazy("anime progress unit singular", "Episode"),
            "plural": pgettext_lazy("anime progress unit plural", "Episodes"),
        },
        "date_key": "end_date",
    },
    MediaTypes.MANGA.value: {
        "sources": [Sources.MAL, Sources.MANGAUPDATES, Sources.ANILIST],
        "default_source": Sources.MAL,
        "sample_query": "Berserk",
        "unicode_icon": "📚",
        "verb": {
            "present": pgettext_lazy("manga tracking verb present", "read"),
            "past": pgettext_lazy("manga tracking verb past", "read"),
        },
        "activity": "read",
        "text_color": COLORS["red"]["text"],
        "stats_color": COLORS["red"]["hex"],
        "svg_icon": """
            <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2
            0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>
            <path d="M14 2v4a2 2 0 0 0 2 2h4"/>
            <path d="M10 9H8"/>
            <path d="M16 13H8"/>
            <path d="M16 17H8"/>""",
        "date_key": "end_date",
        "unit": {
            # Translators: Short label for the chapter progress unit.
            "short": pgettext_lazy("manga progress unit short", "#"),
            "singular": pgettext_lazy("manga progress unit singular", "Chapter"),
            "plural": pgettext_lazy("manga progress unit plural", "Chapters"),
        },
    },
    MediaTypes.GAME.value: {
        "sources": [Sources.IGDB],
        "default_source": Sources.IGDB,
        "sample_query": "Half-Life",
        "unicode_icon": "🎮",
        "verb": {
            "present": pgettext_lazy("game tracking verb present", "play"),
            "past": pgettext_lazy("game tracking verb past", "played"),
        },
        "activity": "play",
        "text_color": COLORS["yellow"]["text"],
        "stats_color": COLORS["yellow"]["hex"],
        "svg_icon": """
            <line x1="6" x2="10" y1="11" y2="11"/>
            <line x1="8" x2="8" y1="9" y2="13"/>
            <line x1="15" x2="15.01" y1="12" y2="12"/>
            <line x1="18" x2="18.01" y1="10" y2="10"/>
            <path d="M17.32 5H6.68a4 4 0 0 0-3.978
            3.59c-.006.052-.01.101-.017.152C2.6049.416
            2 14.456 2 16a3 3 0 0 0 3 3c1 0 1.5-.5
            2-1l1.414-1.414A2 2 0 0 1 9.828 16h4.344a2
            2 0 0 1 1.414.586L17 18c.5.5 1 1 2 1a3 3 0 0 0
            3-3c0-1.545-.604-6.584-.685-7.258-.007-.05-.011-.1-.017-.151A4
            4 0 0 0 17.32 5z"/>""",
        "date_key": "release_date",
    },
    MediaTypes.BOOK.value: {
        "sources": [Sources.HARDCOVER, Sources.OPENLIBRARY],
        "default_source": Sources.HARDCOVER,
        "sample_query": "The Great Gatsby",
        "unicode_icon": "📖",
        "verb": {
            "present": pgettext_lazy("book tracking verb present", "read"),
            "past": pgettext_lazy("book tracking verb past", "read"),
        },
        "activity": "read",
        "text_color": COLORS["fuchsia"]["text"],
        "stats_color": COLORS["fuchsia"]["hex"],
        "svg_icon": """
            <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5
            2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>""",
        "date_key": "publish_date",
        "unit": {
            # Translators: Short label for the page progress unit.
            "short": pgettext_lazy("book progress unit short", "P"),
            "singular": pgettext_lazy("book progress unit singular", "Page"),
            "plural": pgettext_lazy("book progress unit plural", "Pages"),
        },
    },
    MediaTypes.COMIC.value: {
        "sources": [Sources.COMICVINE],
        "default_source": Sources.COMICVINE,
        "sample_query": "Batman",
        "unicode_icon": "📕",
        "verb": {
            "present": pgettext_lazy("comic tracking verb present", "read"),
            "past": pgettext_lazy("comic tracking verb past", "read"),
        },
        "activity": "read",
        "text_color": COLORS["cyan"]["text"],
        "stats_color": COLORS["cyan"]["hex"],
        "svg_icon": """
            <rect width="8" height="18" x="3" y="3" rx="1"/>
            <path d="M7 3v18"/>
            <path d="M20.4 18.9c.2.5-.1 1.1-.6 1.3l-1.9.7c-.5.2-1.1-.1-1.3-.6L11.1
            5.1c-.2-.5.1-1.1.6-1.3l1.9-.7c.5-.2 1.1.1 1.3.6Z"/>""",
        "unit": {
            # Translators: Short label for the comic issue progress unit.
            "short": pgettext_lazy("comic progress unit short", "#"),
            "singular": pgettext_lazy("comic progress unit singular", "Issue"),
            "plural": pgettext_lazy("comic progress unit plural", "Issues"),
        },
    },
    MediaTypes.BOARDGAME.value: {
        "sources": [Sources.BGG],
        "default_source": Sources.BGG,
        "sample_query": "Catan",
        "unicode_icon": "🎲",
        "verb": {
            "present": pgettext_lazy("board game tracking verb present", "play"),
            "past": pgettext_lazy("board game tracking verb past", "played"),
        },
        "activity": "play",
        "text_color": COLORS["lime"]["text"],
        "stats_color": COLORS["lime"]["hex"],
        "svg_icon": """
            <rect width="18" height="18" x="3" y="3" rx="2" ry="2"/>
            <circle cx="8" cy="8" r="2"/>
            <path d="M16 8h-2"/>
            <circle cx="16" cy="16" r="2"/>
            <path d="M8 16v-2"/>""",
        "unit": {
            # Translators: Short label for the board game play progress unit.
            "short": pgettext_lazy("board game progress unit short", "#"),
            "singular": pgettext_lazy("board game progress unit singular", "Play"),
            "plural": pgettext_lazy("board game progress unit plural", "Plays"),
        },
        "date_key": "year",
    },
}

# --- Status Configuration ---
STATUS_CONFIG = {
    Status.COMPLETED.value: {
        "text_color": COLORS["emerald"]["text"],
        "stats_color": COLORS["emerald"]["hex"],
        "background_color": COLORS["emerald"]["background"],
        "background_color_strong": COLORS["emerald"]["background_strong"],
        "button_color": COLORS["emerald"]["button"],
        "icon": "app/icons/states/completed.svg",
    },
    Status.IN_PROGRESS.value: {
        "text_color": COLORS["indigo"]["text"],
        "stats_color": COLORS["indigo"]["hex"],
        "background_color": COLORS["indigo"]["background"],
        "background_color_strong": COLORS["indigo"]["background_strong"],
        "button_color": COLORS["indigo"]["button"],
        "icon": "app/icons/states/in-progress.svg",
    },
    Status.PAUSED.value: {
        "text_color": COLORS["orange"]["text"],
        "stats_color": COLORS["orange"]["hex"],
        "background_color": COLORS["orange"]["background"],
        "background_color_strong": COLORS["orange"]["background_strong"],
        "button_color": COLORS["orange"]["button"],
        "icon": "app/icons/states/paused.svg",
    },
    Status.PLANNING.value: {
        "text_color": COLORS["sky"]["text"],
        "stats_color": COLORS["sky"]["hex"],
        "background_color": COLORS["sky"]["background"],
        "background_color_strong": COLORS["sky"]["background_strong"],
        "button_color": COLORS["sky"]["button"],
        "icon": "app/icons/states/planning.svg",
    },
    Status.DROPPED.value: {
        "text_color": COLORS["red"]["text"],
        "stats_color": COLORS["red"]["hex"],
        "background_color": COLORS["red"]["background"],
        "background_color_strong": COLORS["red"]["background_strong"],
        "button_color": COLORS["red"]["button"],
        "icon": "app/icons/states/dropped.svg",
    },
    Status.BACKLOG.value: {
        "text_color": COLORS["purple"]["text"],
        "stats_color": COLORS["purple"]["hex"],
        "background_color": COLORS["purple"]["background"],
        "background_color_strong": COLORS["purple"]["background_strong"],
        "button_color": COLORS["purple"]["button"],
        "icon": "app/icons/states/planning.svg",
    },
    Status.WISHLIST.value: {
        "text_color": COLORS["fuchsia"]["text"],
        "stats_color": COLORS["fuchsia"]["hex"],
        "background_color": COLORS["fuchsia"]["background"],
        "background_color_strong": COLORS["fuchsia"]["background_strong"],
        "button_color": COLORS["fuchsia"]["button"],
        "icon": "app/icons/states/planning.svg",
    },
    Status.OWNED.value: {
        "text_color": COLORS["cyan"]["text"],
        "stats_color": COLORS["cyan"]["hex"],
        "background_color": COLORS["cyan"]["background"],
        "background_color_strong": COLORS["cyan"]["background_strong"],
        "button_color": COLORS["cyan"]["button"],
        "icon": "app/icons/states/planning.svg",
    },
    Status.AVAILABLE.value: {
        "text_color": COLORS["lime"]["text"],
        "stats_color": COLORS["lime"]["hex"],
        "background_color": COLORS["lime"]["background"],
        "background_color_strong": COLORS["lime"]["background_strong"],
        "button_color": COLORS["lime"]["button"],
        "icon": "app/icons/states/planning.svg",
    },
    Status.ENDLESS.value: {
        "text_color": COLORS["blue"]["text"],
        "stats_color": COLORS["blue"]["hex"],
        "background_color": COLORS["blue"]["background"],
        "background_color_strong": COLORS["blue"]["background_strong"],
        "button_color": COLORS["blue"]["button"],
        "icon": "app/icons/states/in-progress.svg",
    },
    Status.ACTIVE.value: {
        "text_color": COLORS["yellow"]["text"],
        "stats_color": COLORS["yellow"]["hex"],
        "background_color": COLORS["yellow"]["background"],
        "background_color_strong": COLORS["yellow"]["background_strong"],
        "button_color": COLORS["yellow"]["button"],
        "icon": "app/icons/states/in-progress.svg",
    },
    Status.LAPSED.value: {
        "text_color": COLORS["orange"]["text"],
        "stats_color": COLORS["orange"]["hex"],
        "background_color": COLORS["orange"]["background"],
        "background_color_strong": COLORS["orange"]["background_strong"],
        "button_color": COLORS["orange"]["button"],
        "icon": "app/icons/states/paused.svg",
    },
    Status.RETIRED.value: {
        "text_color": COLORS["red"]["text"],
        "stats_color": COLORS["red"]["hex"],
        "background_color": COLORS["red"]["background"],
        "background_color_strong": COLORS["red"]["background_strong"],
        "button_color": COLORS["red"]["button"],
        "icon": "app/icons/states/dropped.svg",
    },
}

# --- Journal Accent Configuration ---
# The journal badge is a filled circle with a white icon, so it uses each
# status's stronger background and its icon from STATUS_CONFIG. Only the
# non-status accents ("score", "default") are defined here.
JOURNAL_ACCENT_EXTRA = {
    "score": {
        "background": COLORS["yellow"]["background_strong"],
        "icon": "app/icons/star.svg",
    },
    "default": {
        "background": "bg-slate-500",
        "icon": "app/icons/history.svg",
    },
}


def get_config(media_type):
    """Get the full config dictionary for a media type."""
    return MEDIA_TYPE_CONFIG.get(media_type)


def get_property(media_type, prop_name):
    """Get a specific property for a media type."""
    config = get_config(media_type)
    try:
        return config[prop_name]
    except KeyError:
        msg = f"Property '{prop_name}' not found for media type '{media_type}'."
        raise KeyError(msg) from None


def get_sources(media_type):
    """Get the list of sources for a media type."""
    return get_property(media_type, "sources")


def get_default_source_name(media_type, preferred=None):
    """Return the source to search: the user's choice for the type, else ours."""
    chosen = (preferred or {}).get(media_type)
    if chosen:
        for source in get_sources(media_type):
            if source.value == chosen:
                return source
    return get_property(media_type, "default_source")


def get_source_order(media_type, preferred=None):
    """Return every source of a type in the order to try them."""
    sources = get_sources(media_type)
    wanted = [get_default_source_name(media_type, preferred)]
    second = (preferred or {}).get(f"{media_type}_then")
    wanted += [s for s in sources if s.value == second]
    return list(dict.fromkeys([*wanted, *sources]))


def get_sample_query(media_type):
    """Get the sample search query."""
    return get_property(media_type, "sample_query")


def get_sample_search_url(media_type):
    """Get the full sample search URL."""
    if media_type == MediaTypes.SEASON.value:
        media_type = MediaTypes.TV.value

    query = get_sample_query(media_type)

    base_url = reverse("search")
    query_params = {"media_type": media_type, "q": query}
    return f"{base_url}?{urlencode(query_params)}"


def get_unicode_icon(media_type):
    """Get the unicode icon."""
    return get_property(media_type, "unicode_icon")


def get_activity(media_type):
    """Get the activity (watch, read or play) used to pick history phrases."""
    return get_property(media_type, "activity")


def get_translated_verb(media_type, past_tense):
    """Get the translated verb (present or past tense)."""
    verbs = get_property(media_type, "verb")
    return verbs["past" if past_tense else "present"]


def get_text_color(media_type):
    """Get the text color class."""
    return get_property(media_type, "text_color")


def get_stats_color(media_type):
    """Get the stats color."""
    return get_property(media_type, "stats_color")


def get_svg_icon(media_type):
    """Get the SVG path data."""
    return get_property(media_type, "svg_icon")


def get_date_key(media_type):
    """Get the primary date key used for fetching release/start dates."""
    return get_property(media_type, "date_key")


def get_translated_unit(media_type, *, plural=False):
    """Get the translated singular or plural unit of measurement."""
    unit = get_property(media_type, "unit")
    return unit["plural" if plural else "singular"]


def get_translated_short_unit(media_type):
    """Get the translated short unit of measurement."""
    return get_property(media_type, "unit")["short"]


def get_status_config(status):
    """Get the full config dictionary for a status."""
    return STATUS_CONFIG.get(status)


def get_status_property(status, prop_name):
    """Get a specific property for a status."""
    config = get_status_config(status)
    if config is None:
        msg = f"Status '{status}' not found in configuration."
        raise KeyError(msg)
    try:
        return config[prop_name]
    except KeyError:
        msg = f"Property '{prop_name}' not found for status '{status}'."
        raise KeyError(msg) from None


def get_status_text_color(status):
    """Get the text color class for a status."""
    return get_status_property(status, "text_color")


def get_status_stats_color(status):
    """Get the stats color for a status."""
    return get_status_property(status, "stats_color")


def get_status_background_color(status):
    """Get the background color for a status."""
    return get_status_property(status, "background_color")


def get_status_button_color(status):
    """Get the button background and hover classes for a status."""
    return get_status_property(status, "button_color")


def get_status_icon(status):
    """Get the icon template for a status."""
    return get_status_property(status, "icon")


def get_journal_accent(accent):
    """Get the badge background class and icon template for a journal accent.

    Status accents reuse the status colour and icon from :data:`STATUS_CONFIG`;
    ``"score"`` and ``"default"`` are the non-status accents.
    """
    status = get_status_config(accent)
    if status:
        return {
            "background": status["background_color_strong"],
            "icon": status["icon"],
        }
    return JOURNAL_ACCENT_EXTRA.get(accent, JOURNAL_ACCENT_EXTRA["default"])


# Statuses a game can have: playing states, plans (planning, backlog, wishlist) and
# owning without playing. The Steam import lists unplayed games as Owned.
GAME_STATUSES = (
    Status.IN_PROGRESS.value,
    Status.PAUSED.value,
    Status.DROPPED.value,
    Status.COMPLETED.value,
    Status.ENDLESS.value,
    Status.PLANNING.value,
    Status.BACKLOG.value,
    Status.WISHLIST.value,
    Status.OWNED.value,
)
BASIC_STATUSES = (
    Status.IN_PROGRESS.value,
    Status.COMPLETED.value,
    Status.PLANNING.value,
    Status.PAUSED.value,
    Status.DROPPED.value,
)


def status_labels(media_type):
    """Return {value: label} of every status, worded for the media type."""
    labels = dict(Status.choices)
    if media_type == MediaTypes.GAME.value:
        labels[Status.IN_PROGRESS.value] = pgettext_lazy("status", "Playing")
    return labels


def statuses_for(media_type, user=None):
    """Return (value, label) pairs of the statuses offered for a media type.

    A user's own choice replaces the default, but a status already on one of
    their entries is always offered.
    """
    labels = status_labels(media_type)
    default = GAME_STATUSES if media_type == MediaTypes.GAME.value else BASIC_STATUSES
    chosen = (user.offered_statuses or {}).get(media_type) if user else None
    if not chosen:
        chosen = default
    if user:
        model = apps.get_model("app", media_type)
        if any(f.name == "status" for f in model._meta.fields):
            used = model.objects.filter(user=user).values_list("status", flat=True)
            chosen = [*chosen, *set(used.order_by())]
    order = [*default, *(s for s in Status.values if s not in default)]
    return [(s, labels[s]) for s in order if s in chosen]
