"""Automatic relation sources: TMDB collections and Wikidata franchise nodes.

Fetchers take and return plain dicts so tests need no network.
"""

import logging
from itertools import pairwise

import requests
from django.conf import settings

from catalog.models import ExternalId
from relations.models import Franchise, FranchiseMembership, Relation

logger = logging.getLogger(__name__)

TMDB_BASE = "https://api.themoviedb.org/3"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
# Wikidata property "part of the series"; P1434 "takes place in fictional universe"
# is left out on purpose, it is too broad for a franchise page.
PART_OF_SERIES = "P179"
MEDIA_FRANCHISE = "P8345"  # the cross-media franchise node (MCU, One Piece)


def link(from_work, to_work, type_, source="manual", status="accepted"):
    """Create (or return) a typed edge between two works."""
    relation, _ = Relation.objects.get_or_create(
        from_work=from_work,
        to_work=to_work,
        type=type_,
        defaults={"source": source, "status": status},
    )
    return relation


def fetch_tmdb_collection(movie_id):
    """Return TMDB's collection (id, name, parts) for a movie, or None."""
    headers = {"Accept": "application/json"}
    params = {"api_key": settings.TMDB_API}
    movie = requests.get(
        f"{TMDB_BASE}/movie/{movie_id}",
        params=params,
        headers=headers,
        timeout=settings.REQUEST_TIMEOUT,
    )
    movie.raise_for_status()
    collection = movie.json().get("belongs_to_collection")
    if not collection:
        return None
    parts = requests.get(
        f"{TMDB_BASE}/collection/{collection['id']}",
        params=params,
        headers=headers,
        timeout=settings.REQUEST_TIMEOUT,
    )
    parts.raise_for_status()
    return parts.json()


def apply_tmdb_collection(collection):
    """Put the works of a TMDB collection into one franchise, ordered by release.

    Only parts already in the catalog are linked. Returns the franchise or None.
    """
    if not collection:
        return None
    works = []
    for part in sorted(
        collection.get("parts", []),
        key=lambda p: p.get("release_date") or "9999",
    ):
        ext = (
            ExternalId.objects.filter(namespace="tmdb:movie", value=str(part["id"]))
            .select_related("work")
            .first()
        )
        if ext:
            works.append(ext.work)
    if len(works) < 2:  # noqa: PLR2004
        return None
    franchise, _ = Franchise.objects.get_or_create(
        name=collection["name"], kind=Franchise.Kind.SERIES
    )
    for work in works:
        FranchiseMembership.objects.get_or_create(
            franchise=franchise,
            work=work,
            defaults={"source": "tmdb_collection"},
        )
    for earlier, later in pairwise(works):
        link(later, earlier, Relation.Type.PREQUEL, source="tmdb_collection")
        link(earlier, later, Relation.Type.SEQUEL, source="tmdb_collection")
    return franchise


def fetch_wikidata_qid(prop, value):
    """Return the Wikidata item whose external-id property equals value, or None."""
    response = requests.get(
        WIKIDATA_API,
        params={
            "action": "query",
            "list": "search",
            "srsearch": f"haswbstatement:{prop}={value}",
            "format": "json",
        },
        timeout=settings.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    hits = response.json().get("query", {}).get("search", [])
    return hits[0]["title"] if hits else None


def fetch_wikidata_series(qid):
    """Return {qid, label} for the series a Wikidata item is part of, or None."""
    response = requests.get(
        WIKIDATA_API,
        params={
            "action": "wbgetentities",
            "ids": qid,
            "props": "claims",
            "format": "json",
        },
        timeout=settings.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    claims = response.json().get("entities", {}).get(qid, {}).get("claims", {})
    pairs = [(MEDIA_FRANCHISE, "franchise"), (PART_OF_SERIES, "series")]
    for prop, kind in pairs:
        if not claims.get(prop):
            continue
        claim = claims[prop][0]
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value", {})
        series = value.get("id")
        if series:
            label = requests.get(
                WIKIDATA_API,
                params={
                    "action": "wbgetentities",
                    "ids": series,
                    "props": "labels",
                    "languages": "en",
                    "format": "json",
                },
                timeout=settings.REQUEST_TIMEOUT,
            )
            label.raise_for_status()
            name = (
                label.json()
                .get("entities", {})
                .get(series, {})
                .get("labels", {})
                .get("en", {})
                .get("value", series)
            )
            return {"qid": series, "label": name, "kind": kind}
    return None


def apply_wikidata_series(work, series):
    """Attach a work to the Wikidata franchise node it is part of."""
    if not series:
        return None
    franchise, _ = Franchise.objects.get_or_create(
        wikidata_qid=series["qid"],
        defaults={
            "name": series["label"],
            "kind": series.get("kind", Franchise.Kind.SERIES),
        },
    )
    FranchiseMembership.objects.get_or_create(
        franchise=franchise,
        work=work,
        defaults={"source": "wikidata"},
    )
    return franchise
