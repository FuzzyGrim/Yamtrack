"""Find add-ons (DLC, packs, soundtracks) in owned games and link them to a base."""

import re

from catalog.models import Kind, Work
from relations.models import Relation

ADDON_WORDS = re.compile(
    r"\b(dlc|season pass|expansion|soundtrack|artbook|art book|ost|"
    r"starter pack|supporter pack|bonus content|upgrade|deluxe upgrade)\b",
    re.IGNORECASE,
)
EDITION_WORDS = re.compile(
    r"\b(extended|director'?s cut|remaster(ed)?|special edition|collector'?s|"
    r"anniversary|definitive|deluxe|expanded|ultimate|complete edition)\b",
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
        whole = low.startswith(o) and not low[len(o) : len(o) + 1].isalnum()
        if o != low and whole and (best is None or len(o) > len(best)):
            best = other
    if best is None:
        head = SPLIT.split(title)[0].strip()
        if head and head.lower() != low and head in titles:
            best = head
    return best


def addon_works(*, accepted_only=False):
    """Return every work linked as an add-on of another, unless rejected."""
    links = Relation.objects.filter(type=Relation.Type.ADDON).exclude(
        status=Relation.Status.REJECTED
    )
    if accepted_only:
        links = links.filter(status=Relation.Status.ACCEPTED)
    return Work.objects.filter(id__in=links.values("from_work_id"))


def addon_ids(works):
    """Return ids of works that are already an add-on of something."""
    return set(
        Relation.objects.filter(type=Relation.Type.ADDON, from_work__in=works)
        .exclude(status=Relation.Status.REJECTED)
        .values_list("from_work_id", flat=True)
    )


def link(works, *, apply=False):
    """Propose a base work for add-on and edition titles; return (linked, unmatched).

    Games are matched on add-on words, other kinds on edition words, and only
    against a title of the same kind in the same set. Each guess waits in the
    review queue. Safe to repeat.
    """
    works = list(works)
    by_kind = {}
    for w in works:
        by_kind.setdefault(w.kind, {})[w.title] = w
    linked, unmatched = [], []
    for work in works:
        guess = (
            looks_like_addon(work.title)
            if work.kind == Kind.GAME
            else bool(EDITION_WORDS.search(work.title))
        )
        if not guess:
            continue
        by_title = by_kind[work.kind]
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
                defaults={
                    "source": "title-match",
                    "confidence": 0.7,
                    "status": Relation.Status.SUGGESTED,
                },
            )
    return linked, unmatched


def user_works(user):
    """Return the works a user holds."""
    return Work.objects.filter(entitlements__user=user).distinct()
