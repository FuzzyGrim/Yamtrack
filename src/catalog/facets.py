"""One facet declaration per medium: sidebar sub-entries and list filters."""

from dataclasses import dataclass

from django.db.models import Q

from app import anime_format
from catalog import taxonomy
from catalog.models import ComicDetail


@dataclass(frozen=True)
class Facet:
    """One facet: its address key, its values and how a value filters a list."""

    key: str
    label: str
    choices: tuple  # (value, label)
    query: object  # value -> Q on a media list
    sidebar: str = ""  # sidebar entry label with {}, empty for none


def _field(path):
    return lambda value: Q(**{path: value})


def _comic(name, sidebar=""):
    field = ComicDetail._meta.get_field(name)
    return Facet(
        name,
        str(field.verbose_name).capitalize(),
        tuple((v, label) for v, label in field.choices if v),
        _field(f"item__work__comic__{name}"),
        sidebar,
    )


def origin_q(media_type, values):
    """Comic works of these origins. An unset manga row is manga, a comic western."""
    q = Q(item__work__comic__origin__in=values)
    default = "manga" if media_type == "manga" else "western"
    if default in values:
        q |= Q(item__work__comic__isnull=True) | Q(item__work__comic__origin="")
    return q


def work_origin_q(value):
    """origin_q for catalogue works, which are not tied to one media type."""
    unset = Q(comic__isnull=True) | Q(comic__origin="")
    q = Q(comic__origin=value)
    if value == "manga":
        q |= unset & Q(item__media_type="manga")
    elif value == "western":
        q |= unset & ~Q(item__media_type="manga")
    return q


def _origin(media_type):
    base = _comic("origin")
    return Facet(
        base.key,
        base.label,
        base.choices,
        lambda value: origin_q(media_type, (value,)),
    )


SHELVES = (
    ("academic", "Academic and research papers"),
    ("fanfic", "Fanfic"),
    ("other", "Other"),
)


def shelf_q(value):
    """Return the Q of one reading shelf."""
    if value == "academic":
        return Q(item__work__book__category__in=taxonomy.ACADEMIC)
    if value == "fanfic":
        return Q(item__work__book__category="Fanfic")
    # Other also holds every book nobody has sorted yet.
    return Q(item__work__book__isnull=True) | Q(
        item__work__book__category__in=("", taxonomy.OTHER)
    )


_COMICS = (
    _comic("format"),
    _comic("demographic"),
    _comic("publication_status"),
    _comic("reading_direction"),
)

# Movies, shows and games have none yet (games filter by system on their own).
DECLARED = {
    "anime": (
        Facet(
            "kind",
            "Format",
            tuple(anime_format.KINDS),
            anime_format.kind_q,
            "Anime {}",
        ),
    ),
    "comic": (_origin("comic"), *_COMICS),
    "manga": (_origin("manga"), *_COMICS),
    "book": (
        Facet("shelf", "Shelf", SHELVES, shelf_q),
        Facet(
            "category",
            "Category",
            tuple((name, name) for name in taxonomy.names()),
            _field("item__work__book__category"),
        ),
        Facet(
            "audiobook",
            "Audiobook",
            (("yes", "Audiobooks"),),
            lambda _value: Q(item__work__book__audiobook=True),
            "{}",
        ),
    ),
}


def declared(media_type):
    """Return the facets of one medium."""
    return DECLARED.get(media_type, ())


def apply(media_type, params, queryset):
    """Filter by the facets named in params. Returns (queryset, active values)."""
    active = {}
    for facet in declared(media_type):
        value = params.get(facet.key, "")
        if value in dict(facet.choices):
            queryset = queryset.filter(facet.query(value))
            active[facet.key] = value
    return queryset, active
