# ruff: noqa: E501
"""The grouped sidebar: categories with sub-categories, built per user and page."""

from django.urls import reverse

from app.templatetags.app_tags import media_type_readable_plural

# Which category each Yamtrack media type lives in.
CATEGORY = {
    "movie": "watch",
    "tv": "watch",
    "season": "watch",
    "anime": "watch",
    "game": "play",
    "boardgame": "play",
    "book": "read",
    "manga": "read",
    "comic": "read",
}
ICONS = {
    "watch": '<rect x="2" y="4" width="20" height="14" rx="2"/><path d="M8 21h8M12 18v3"/>',
    "play": '<rect x="2" y="7" width="20" height="11" rx="4"/><path d="M7 12h4M9 10v4M15 11h.01M17 13h.01"/>',
    "read": '<path d="M4 4h6a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4zM20 4h-6a3 3 0 0 0-3 3"/>',
    "listen": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "events": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "video": '<circle cx="12" cy="12" r="10"/><path d="m10 8 6 4-6 4z"/>',
    "collection": '<path d="m12 2 9 5-9 5-9-5zM3 12l9 5 9-5M3 17l9 5 9-5"/>',
    "social": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
    "diary": '<path d="M12 8v4l3 2"/><circle cx="12" cy="12" r="10"/>',
}
LABELS = {
    "watch": "Watch",
    "play": "Play",
    "read": "Read",
    "listen": "Listen",
    "events": "Events",
    "video": "Video",
    "collection": "Collection",
    "social": "Friends",
    "diary": "Diary and journal",
}
# Media categories stay expanded so a list is one click away.
ALWAYS_OPEN = {"watch", "play", "read", "listen"}
ORDER = [
    "diary",
    "watch",
    "play",
    "read",
    "listen",
    "events",
    "video",
    "collection",
    "social",
]
EVENT_TYPES = [
    ("", "All events"),
    ("match", "Matches"),
    ("race", "Races"),
    ("concert", "Concerts"),
    ("theatre", "Theatre"),
]


def _item(label, url, path):
    return {
        "label": label,
        "url": url,
        "active": path == url.split("?")[0] or path.startswith(url.split("?")[0] + "/"),
    }


def build(user, path, enabled_types):
    """Return the ordered groups the sidebar renders."""
    name = user.username
    groups = {key: [] for key in ORDER}
    for media_type in enabled_types:
        key = CATEGORY.get(media_type, "collection")  # never drop a type
        url = reverse("medialist", kwargs={"username": name, "media_type": media_type})
        groups[key].append(_item(media_type_readable_plural(media_type), url, path))
    groups["diary"] += [
        _item("Wants", reverse("ml_wants"), path),
        _item("Diary", reverse("ml_diary"), path),
        _item("Journal", reverse("journal"), path),
    ]
    groups["play"].append(_item("Game library", reverse("ml_library"), path))
    groups["read"].append(_item("Browse by facet", reverse("ml_browse"), path))
    groups["listen"].append(_item("Music", reverse("ml_music", args=[name]), path))
    groups["events"] = [
        _item(label, reverse("ml_events") + (f"?type={v}" if v else ""), path)
        for v, label in EVENT_TYPES
    ]
    groups["video"].append(_item("Videos", reverse("ml_videos"), path))
    groups["collection"] += [
        _item("Franchises", reverse("ml_franchises"), path),
        _item("Lists", reverse("lists"), path),
        _item("Rip queue", reverse("ml_rip_queue"), path),
        _item("Catch up", reverse("ml_catch_up"), path),
        _item("Duplicates", reverse("ml_duplicates"), path),
    ]
    groups["social"] += [
        _item("Friends and plans", reverse("ml_social"), path),
    ]
    out = []
    for key in ORDER:
        items = groups[key]
        if not items:
            continue
        out.append(
            {
                "key": key,
                "label": LABELS[key],
                "icon": ICONS[key],
                "items": items,
                "open": key in ALWAYS_OPEN or any(i["active"] for i in items),
            }
        )
    return out
