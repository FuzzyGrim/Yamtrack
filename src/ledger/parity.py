"""Compare another service's export with what you hold here."""

import csv
import io
import re

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.db.models import Q

from catalog.models import Work

# Title columns of the Letterboxd, IMDb, Goodreads, Simkl and AniList exports.
TITLE_COLUMNS = ("Name", "Title", "series_title", "title")
MAX_ROWS = 50_000


def _norm(title):
    return re.sub(r"\W+", "", str(title).casefold())


def titles_in(raw):
    """Return the titles of a CSV or MyAnimeList XML export. ValueError if neither."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        msg = "The file is not UTF-8 text"
        raise ValueError(msg) from e
    if text.lstrip().startswith("<"):
        try:
            root = ElementTree.fromstring(text)
        except (ElementTree.ParseError, DefusedXmlException) as e:
            msg = "The XML could not be read"
            raise ValueError(msg) from e
        found = [
            node.text
            for tag in ("series_title", "manga_title")
            for node in root.iter(tag)
        ]
    else:
        reader = csv.DictReader(io.StringIO(text))
        column = next(
            (c for c in TITLE_COLUMNS if c in (reader.fieldnames or [])), None
        )
        if column is None:
            msg = f"No title column (one of {', '.join(TITLE_COLUMNS)})"
            raise ValueError(msg)
        found = [row[column] for row in reader]
    return list(dict.fromkeys(t.strip() for t in found if t and t.strip()))[:MAX_ROWS]


def compare(user, raw):
    """Return the export's size and the titles you have no record of."""
    works = Work.objects.filter(
        Q(progress__user=user) | Q(experiences__user=user)
    ).distinct()
    mine = set()
    for title, original in works.values_list("title", "original_title"):
        mine.update((_norm(title), _norm(original)))
    titles = titles_in(raw)
    missing = [t for t in titles if _norm(t) not in mine]
    return {
        "total": len(titles),
        "found": len(titles) - len(missing),
        "missing": missing,
    }
