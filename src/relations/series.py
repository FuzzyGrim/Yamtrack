"""Franchises from titles: "Dark Souls", "Dark Souls II" and "Dark Souls III"."""

import re
from collections import defaultdict

from catalog.models import Work
from relations.models import Franchise, FranchiseMembership

SOURCE = "title_series"
MIN_BASE = 6
SUBTITLE = re.compile(r"\s*(?::| - ).*$")
NUMBER = re.compile(
    r"\s+(?:\d{1,2}|[ivxIVX]{1,5}|part \d+|vol(?:ume|\.)? \d+)$", re.IGNORECASE
)
PREFIX = re.compile(r"^(the|a|an)\s+", re.IGNORECASE)
KINDS = ("game", "book", "comic", "show", "movie")


def base_title(title):
    """Return the series part of a title, lower-cased, or "" when too short."""
    base = SUBTITLE.sub("", title.strip())
    base = NUMBER.sub("", base)
    base = PREFIX.sub("", base).strip().lower()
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
            name = SUBTITLE.sub("", NUMBER.sub("", works[0].title.strip())).strip()
            franchise, _ = Franchise.objects.get_or_create(
                name=name or base.title(), kind=Franchise.Kind.SERIES
            )
            for work in works:
                FranchiseMembership.objects.get_or_create(
                    franchise=franchise, work=work, defaults={"source": SOURCE}
                )
            made += 1
    return made
