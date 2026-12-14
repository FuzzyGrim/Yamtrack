"""Franchises from titles: "Dark Souls", "Dark Souls II" and "Dark Souls III"."""

from collections import defaultdict

from catalog.models import Work
from relations.models import Franchise, FranchiseMembership

SOURCE = "title_series"
MIN_BASE = 6
ROMAN = set("ivx")
ARTICLES = ("the ", "a ", "an ")
KINDS = ("game", "book", "comic", "show", "movie")


def _cut_subtitle(title):
    """Drop everything from the first colon or spaced dash."""
    title = title.strip()
    cuts = [i for i in (title.find(":"), title.find(" - ")) if i >= 0]
    return title[: min(cuts)].strip() if cuts else title


def _is_number(word):
    """Digits (1 or 2), roman numerals up to five letters, as a trailing word."""
    low = word.lower()
    return (low.isdigit() and len(low) <= 2) or (  # noqa: PLR2004
        0 < len(low) <= 5 and set(low) <= ROMAN  # noqa: PLR2004
    )


def _strip_number(title):
    """Drop a trailing number, roman numeral, "part N" or "vol N"."""
    words = title.split()
    if len(words) > 1 and _is_number(words[-1]):
        words.pop()
        if words and words[-1].lower() in ("part", "vol", "vol.", "volume"):
            words.pop()
    elif len(words) > 2 and words[-2].lower() in ("part", "vol", "vol.", "volume"):  # noqa: PLR2004
        words = words[:-2]
    return " ".join(words)


def base_title(title):
    """Return the series part of a title, lower-cased, or "" when too short."""
    base = _strip_number(_cut_subtitle(title)).lower()
    for article in ARTICLES:
        if base.startswith(article):
            base = base[len(article) :]
            break
    base = base.strip()
    return base if len(base) >= MIN_BASE else ""


def apply_title_series():
    """Group same-kind works that share a series base title. Returns groups made."""
    made = 0
    for kind in KINDS:
        groups = defaultdict(list)
        for work in Work.objects.filter(kind=kind).only("id", "title"):
            base = base_title(work.title)
            if base:
                groups[(kind, base)].append(work)
        for (_, base), works in groups.items():
            if len(works) < 2:  # noqa: PLR2004
                continue
            if all(w.franchises.exists() for w in works):
                continue
            name = _strip_number(_cut_subtitle(works[0].title))
            franchise, _ = Franchise.objects.get_or_create(
                name=name or base.title(), kind=Franchise.Kind.SERIES
            )
            for work in works:
                FranchiseMembership.objects.get_or_create(
                    franchise=franchise, work=work, defaults={"source": SOURCE}
                )
            made += 1
    return made
