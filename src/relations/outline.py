"""Build a franchise tree from an outline: headings nest, bullets are works.

    # Marvel
    ## MCU
    - Iron Man (2008)
    ### Disney+ Series
    - Loki (2021)

A heading becomes a franchise inside the heading above it, a bullet "Title (year)"
becomes a work in the heading it sits under. Works are matched to what the catalog
already holds (title and year); the rest are created as stubs so completion counts
them as not done yet. Bold lines such as **Phase 1** only group and are skipped.
"""

import datetime
import re

from catalog.models import Kind, Work
from relations.models import Franchise, FranchiseMembership

HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
BULLET = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")
YEAR = re.compile(r"\((\d{4})")
SHOW_WORDS = ("series", "tv", "disney+", "show")


def _clean(text):
    text = re.sub(r"[*_]+", "", text)
    text = re.sub(r"^[IVXLC]+\.\s+", "", text)
    return re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()


def _title_year(text):
    year = YEAR.search(text)
    title = re.sub(r"\s*\(.*$", "", re.sub(r"[*_]+", "", text)).strip()
    return title, int(year.group(1)) if year else None


def _work(title, year, kind):
    """Find the catalog work for a title and year, or add a stub."""
    found = Work.objects.filter(title__iexact=title)
    if year:
        exact = found.filter(first_release_date__year=year).first()
        found = [exact] if exact else list(found.filter(first_release_date=None))
    work = found[0] if found else None
    if work is None:
        work = Work.objects.create(
            kind=kind,
            title=title,
            first_release_date=datetime.date(year, 1, 1) if year else None,
            facets=["stub"],
        )
    return work


def load(text, root=""):
    """Create the franchises and memberships; return (franchises, works, new_stubs)."""
    stack = []  # (depth, Franchise)
    nodes = works = stubs = 0
    for line in text.splitlines():
        head = HEADING.match(line)
        if head:
            depth, name = len(head.group(1)), _clean(head.group(2))
            if root and not stack:
                name = root
            while stack and stack[-1][0] >= depth:
                stack.pop()
            parent = stack[-1][1] if stack else None
            node, made = Franchise.objects.get_or_create(
                name=name, parent=parent, defaults={"kind": Franchise.Kind.SERIES}
            )
            nodes += made
            if parent and parent.kind != Franchise.Kind.FRANCHISE:
                parent.kind = Franchise.Kind.FRANCHISE
                parent.save(update_fields=["kind"])
            if not parent and node.kind != Franchise.Kind.FRANCHISE:
                node.kind = Franchise.Kind.FRANCHISE
                node.save(update_fields=["kind"])
            stack.append((depth, node))
            continue
        bullet = BULLET.match(line)
        if bullet and stack:
            title, year = _title_year(bullet.group(1))
            if not title:
                continue
            node = stack[-1][1]
            show = any(w in node.name.lower() for w in SHOW_WORDS)
            before = Work.objects.count()
            work = _work(title, year, Kind.SHOW if show else Kind.MOVIE)
            stubs += Work.objects.count() - before
            # bullet order is the recommended order
            _, joined = FranchiseMembership.objects.get_or_create(
                franchise=node,
                work=work,
                defaults={"source": "outline", "rec_order": works},
            )
            works += joined
    return nodes, works, stubs
