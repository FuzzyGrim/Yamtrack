"""Turn IGDB platform names into the few systems you filter games by."""

OS_CHOICES = [
    ("windows", "Windows"),
    ("linux", "Linux"),
    ("macos", "macOS"),
    ("playstation", "PlayStation"),
    ("xbox", "Xbox"),
    ("nintendo", "Nintendo"),
    ("android", "Android"),
    ("ios", "iOS"),
    ("mobile", "Mobile (other)"),
    ("web", "Web"),
]
OS_LABEL = dict(OS_CHOICES)
_RULES = [
    ("windows", ("windows", "dos")),
    ("linux", ("linux", "steamos")),
    ("macos", ("mac", "os x")),
    ("playstation", ("playstation", "psp", "ps vita")),
    ("xbox", ("xbox",)),
    ("nintendo", ("nintendo", "switch", "wii", "game boy", "gamecube", "3ds")),
    ("android", ("android",)),
    ("ios", ("ios", "iphone", "ipad")),
    ("web", ("web browser",)),
]


def buckets(names):
    """Return the system keys for a list (or comma string) of platform names."""
    if isinstance(names, str):
        names = names.split(",")
    found = set()
    for name in names:
        low = str(name).lower()
        found.update(key for key, words in _RULES if any(w in low for w in words))
    return [key for key, _label in OS_CHOICES if key in found]


# What the filter pills offer. PC covers Windows, Linux and macOS.
GROUPS = [
    ("pc", "PC", ("windows", "linux", "macos")),
    ("xbox", "Xbox", ("xbox",)),
    ("playstation", "PlayStation", ("playstation",)),
    ("nintendo", "Nintendo", ("nintendo",)),
    ("mobile", "Mobile", ("mobile", "android", "ios")),
    ("web", "Web", ("web",)),
]
GROUP_LABEL = {key: label for key, label, _systems in GROUPS}
DEFAULT_GROUPS = ["pc", "xbox", "playstation"]


def parse_groups(raw):
    """Return the valid group keys in a comma string, in menu order."""
    wanted = {part.strip() for part in str(raw or "").split(",")}
    return [key for key, _label, _systems in GROUPS if key in wanted]


def group_q(groups):
    """Return a Q that keeps games on any chosen group, or of unknown system."""
    from django.db.models import Q  # noqa: PLC0415

    # "" is unknown, "," is "none, on purpose": neither hides a game
    keep = Q(item__oses="") | Q(item__oses=",")
    for key, _label, systems in GROUPS:
        if key in groups:
            for system in systems:
                keep |= Q(item__oses__contains=f",{system},")
    return keep


def pack(keys):
    """Store keys as ',windows,linux,' so a plain contains filter works."""
    return f",{','.join(keys)}," if keys else ""


def labels(packed):
    """Return display labels for a packed value."""
    return [OS_LABEL[k] for k in packed.strip(",").split(",") if k in OS_LABEL]
