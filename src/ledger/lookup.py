"""Add a book or paper by DOI, arXiv id or ISBN, from the public APIs.

DOI: content negotiation at doi.org (citation.doi.org). arXiv: the export API
(info.arxiv.org). ISBN: the Open Library Books API. None needs a key.
"""

import re
from datetime import date
from urllib.parse import quote, urljoin, urlparse

import requests
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from catalog import taxonomy
from catalog.models import BookDetail, ExternalId, Kind, Work

TIMEOUT = 15
ATOM = "{http://www.w3.org/2005/Atom}"
CSL = "application/vnd.citationstyles.csl+json"
ARXIV = "https://export.arxiv.org/api/query"
OPENLIBRARY = "https://openlibrary.org/api/books"
# A DOI owner can point a redirect anywhere, so only the metadata services pass.
DOI_HOSTS = {
    "doi.org",
    "api.crossref.org",
    "api.datacite.org",
    "data.crosscite.org",
    "data.crossref.org",
}
DOI = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)$", re.IGNORECASE
)
ARXIV_ID = re.compile(
    r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)?"
    r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?(?:\.pdf)?$",
    re.IGNORECASE,
)


def _isbn(text):
    """Return the digits of a valid ISBN-10 or ISBN-13, else None."""
    digits = re.sub(r"[\s-]", "", text.upper().removeprefix("ISBN:"))
    if re.fullmatch(r"\d{9}[\dX]", digits):
        total = sum(
            (10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(digits)
        )
        return digits if total % 11 == 0 else None
    if re.fullmatch(r"\d{13}", digits):
        total = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(digits))
        return digits if total % 10 == 0 else None
    return None


def identify(text):
    """Return (namespace, value) for an identifier, or raise ValueError."""
    text = text.strip()
    if found := DOI.match(text):
        return "doi", found.group(1).lower()
    if found := ARXIV_ID.match(text):
        return "arxiv", found.group(1)
    if digits := _isbn(text):
        return "isbn", digits
    msg = "Enter a DOI, an arXiv id or an ISBN"
    raise ValueError(msg)


def _day(parts):
    try:
        return date(*parts) if len(parts) == 3 else None  # noqa: PLR2004
    except (TypeError, ValueError):
        return None


def _doi(value, get):
    url = f"https://doi.org/{quote(value, safe='/()')}"
    for _ in range(4):
        reply = get(
            url, headers={"Accept": CSL}, timeout=TIMEOUT, allow_redirects=False
        )
        if reply.status_code not in (301, 302, 303, 307, 308):
            break
        url = urljoin(url, reply.headers.get("Location", ""))
        parts = urlparse(url)
        if parts.scheme != "https" or parts.hostname not in DOI_HOSTS:
            msg = "That DOI has no machine readable record"
            raise ValueError(msg)
    if reply.status_code != requests.codes.ok:
        msg = "No record for that DOI"
        raise ValueError(msg)
    data = reply.json()
    title = data.get("title")
    title = title[0] if isinstance(title, list) and title else title
    names = [
        " ".join(filter(None, (a.get("given"), a.get("family"))))
        or a.get("literal", "")
        for a in data.get("author") or []
    ]
    issued = ((data.get("issued") or {}).get("date-parts") or [[]])[0]
    paper = data.get("type") in ("article-journal", "journal-article", "article")
    return {
        "title": title,
        "authors": ", ".join(filter(None, names)),
        "publisher": data.get("publisher") or "",
        "released": _day(issued),
        "pages": None,
        "category": "Research paper" if paper else "Academic",
    }


def _arxiv(value, get):
    reply = get(ARXIV, params={"id_list": value}, timeout=TIMEOUT)
    reply.raise_for_status()
    try:
        entry = ElementTree.fromstring(reply.content).find(f"{ATOM}entry")
    except (ElementTree.ParseError, DefusedXmlException) as e:
        msg = "arXiv sent no readable answer"
        raise ValueError(msg) from e
    title = "" if entry is None else (entry.findtext(f"{ATOM}title") or "")
    if not title or title.strip() == "Error":
        msg = "No paper with that arXiv id"
        raise ValueError(msg)
    published = (entry.findtext(f"{ATOM}published") or "")[:10]
    return {
        "title": " ".join(title.split()),
        "authors": ", ".join(
            a.findtext(f"{ATOM}name") or "" for a in entry.findall(f"{ATOM}author")
        ),
        "publisher": "arXiv",
        "released": _day([int(p) for p in published.split("-") if p.isdecimal()]),
        "pages": None,
        "category": "Research paper",
    }


def _book(value, get):
    key = f"ISBN:{value}"
    reply = get(
        OPENLIBRARY,
        params={"bibkeys": key, "jscmd": "data", "format": "json"},
        timeout=TIMEOUT,
    )
    reply.raise_for_status()
    data = reply.json().get(key)
    if not data:
        msg = "Open Library has no book with that ISBN"
        raise ValueError(msg)
    pages = data.get("number_of_pages")
    return {
        "title": data.get("title"),
        "authors": ", ".join(a.get("name", "") for a in data.get("authors") or []),
        "publisher": ", ".join(p.get("name", "") for p in data.get("publishers") or []),
        "released": None,
        "pages": pages if isinstance(pages, int) and pages > 0 else None,
        "category": taxonomy.classify(
            [s.get("name", "") for s in data.get("subjects") or []]
        ),
    }


def lookup(text, get=requests.get):
    """Return what the identifier's source says about it."""
    namespace, value = identify(text)
    fetch = {"doi": _doi, "arxiv": _arxiv, "isbn": _book}[namespace]
    record = fetch(value, get)
    if not record["title"]:
        msg = "The record has no title"
        raise ValueError(msg)
    return {**record, "namespace": namespace, "value": value}


def add(record):
    """Return the book work of a looked up record, making it once."""
    found = ExternalId.objects.filter(
        namespace=record["namespace"], value=record["value"][:120]
    ).first()
    if found:
        return found.work
    work = Work.objects.create(
        kind=Kind.BOOK,
        title=str(record["title"]),
        first_release_date=record["released"],
    )
    ExternalId.objects.create(
        work=work, namespace=record["namespace"], value=record["value"][:120]
    )
    BookDetail.objects.create(
        work=work,
        authors=record["authors"][:500],
        publisher=record["publisher"][:200],
        pages=record["pages"],
        isbn=record["value"] if record["namespace"] == "isbn" else "",
        category=record["category"] if record["category"] in taxonomy.names() else "",
    )
    return work
