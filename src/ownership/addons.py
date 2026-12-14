"""Find add-ons (DLC, packs, soundtracks) in owned games and link them to a base."""

import re

from catalog.models import Kind, Work
from relations.models import Relation

ADDON_WORDS = re.compile(
    r"\b(dlc|season pass|expansion|soundtrack|artbook|art book|ost|"
    r"starter pack|supporter pack|bonus content|upgrade|deluxe upgrade)\b",
    re.IGNORECASE,
)
SPLIT = re.compile(r"\s-\s|:\s|\s\(")


def looks_like_addon(title):
    """Return True when a title reads like add-on content."""
    return bool(ADDON_WORDS.search(title))


def parent_for(title, titles):
    """Return the longest other title that the add-on title starts with, or None."""
    low = title.lower()
    best = None
    for other in titles:
        o = other.lower()
        if o != low and low.startswith(o) and (best is None or len(o) > len(best)):
            best = other
    if best is None:
        head = SPLIT.split(title)[0].strip()
        if head and head.lower() != low and head in titles:
            best = head
    return best


def addon_ids(works):
    """Return ids of works that are already an add-on of something."""
    return set(
        Relation.objects.filter(type=Relation.Type.ADDON, from_work__in=works)
        .exclude(status=Relation.Status.REJECTED)
        .values_list("from_work_id", flat=True)
    )


def link(works, *, apply=False):
    """Link add-on-looking games to their base game; return (linked, unmatched).

    Only games whose title reads like an add-on are touched, and only when a base
    game with a matching title exists in the same set. Safe to repeat.
    """
    games = [w for w in works if w.kind == Kind.GAME]
    by_title = {w.title: w for w in games}
    linked, unmatched = [], []
    for work in games:
        if not looks_like_addon(work.title):
            continue
        parent = parent_for(work.title, set(by_title))
        if parent is None:
            unmatched.append(work.title)
            continue
        linked.append((work.title, parent))
        if apply:
            Relation.objects.get_or_create(
                from_work=work,
                to_work=by_title[parent],
                type=Relation.Type.ADDON,
                defaults={"source": "title-match", "confidence": 0.7},
            )
    return linked, unmatched


def user_works(user):
    """Return the works a user holds."""
    return Work.objects.filter(entitlements__user=user).distinct()
