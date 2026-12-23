"""Extra facts for board games, visual novels and film ratings.

Each fetch is a button on the work page, so nothing is looked up unasked.
"""

import re

import requests
from django.conf import settings

from app.models import MediaTypes, Sources
from app.providers import bgg
from catalog.models import BoardGameDetail, ExternalId, FieldClaim, VisualNovelDetail

TIMEOUT = 10
VNDB = "https://api.vndb.org/kana/vn"  # public, no key, non-commercial use
OMDB = "https://www.omdbapi.com/"
OMDB_RATINGS = {
    "Internet Movie Database": "imdb_rating",
    "Rotten Tomatoes": "rotten_tomatoes",
    "Metacritic": "metacritic",
}


def _numbers(text):
    return [int(n) for n in re.findall(r"\d+", str(text or ""))]


def _facet(work, name):
    if name not in (work.facets or []):
        work.facets = [*(work.facets or []), name]
        work.save(update_fields=["facets"])


def save_board_game(work, fields):
    """Store typed board game facts and mark the work as a board game."""
    row, _ = BoardGameDetail.objects.update_or_create(work=work, defaults=fields)
    _facet(work, "board_game")
    return row


def save_visual_novel(work, fields):
    """Store typed visual novel facts and mark the work as a visual novel."""
    row, _ = VisualNovelDetail.objects.update_or_create(work=work, defaults=fields)
    _facet(work, "visual_novel")
    return row


def fill_board_game(work, fetch=None):
    """Fill board game facts from BoardGameGeek."""
    item = work.item
    if item is None or item.media_type != MediaTypes.BOARDGAME.value:
        msg = "Only a board game tracked from BoardGameGeek can be filled"
        raise ValueError(msg)
    if item.source != Sources.BGG.value:
        msg = "This board game has no BoardGameGeek id"
        raise ValueError(msg)
    facts = (fetch or bgg.boardgame)(item.media_id)["details"]
    players = _numbers(facts.get("players"))
    minutes = _numbers(facts.get("playtime"))
    age = _numbers(facts.get("min_age"))
    return save_board_game(
        work,
        {
            "min_players": players[0] if players else None,
            "max_players": players[-1] if players else None,
            "minutes": minutes[0] if minutes else None,
            "min_age": age[0] if age else None,
            "designers": (facts.get("designers") or "")[:500],
        },
    )


def fill_visual_novel(work, vndb_id="", post=requests.post):
    """Fill visual novel facts from VNDB, by id or by the best title match."""
    vndb_id = vndb_id.strip().lower()
    if vndb_id and not re.fullmatch(r"v\d+", vndb_id):
        msg = "A VNDB id looks like v17"
        raise ValueError(msg)
    reply = post(
        VNDB,
        json={
            "filters": ["id", "=", vndb_id] if vndb_id else ["search", "=", work.title],
            "fields": "title, length_minutes, developers.name",
            "results": 1,
        },
        timeout=TIMEOUT,
    )
    reply.raise_for_status()
    found = reply.json().get("results") or []
    if not found:
        msg = "VNDB knows no such visual novel"
        raise ValueError(msg)
    row = found[0]
    return save_visual_novel(
        work,
        {
            "vndb_id": row.get("id", "")[:12],
            "minutes": row.get("length_minutes"),
            "developers": ", ".join(
                d["name"] for d in row.get("developers") or [] if d.get("name")
            )[:500],
        },
    )


def fill_omdb(work, get=requests.get):
    """Store IMDb, Rotten Tomatoes and Metacritic ratings from OMDb."""
    if not settings.OMDB_API_KEY:
        msg = "OMDB_API_KEY is not set on the server"
        raise ValueError(msg)
    imdb = ExternalId.objects.filter(work=work, namespace="imdb:title").first()
    params = {"apikey": settings.OMDB_API_KEY}
    if imdb:
        params["i"] = imdb.value
    else:
        params["t"] = work.title
        if work.first_release_date:
            params["y"] = work.first_release_date.year
    reply = get(OMDB, params=params, timeout=TIMEOUT)
    # the key is in the address, so never let requests put it in a message
    if not reply.ok:
        msg = f"OMDb answered {reply.status_code}"
        raise ValueError(msg)
    body = reply.json()
    if body.get("Response") != "True":
        msg = body.get("Error") or "OMDb knows no such title"
        raise ValueError(msg)
    saved = 0
    for rating in body.get("Ratings") or []:
        field = OMDB_RATINGS.get(rating.get("Source"))
        if field:
            FieldClaim.objects.update_or_create(
                work=work,
                field=field,
                source="omdb",
                defaults={"value": rating.get("Value", "")},
            )
            saved += 1
    if not imdb and body.get("imdbID"):
        ExternalId.objects.get_or_create(
            namespace="imdb:title", value=body["imdbID"], defaults={"work": work}
        )
    return saved
