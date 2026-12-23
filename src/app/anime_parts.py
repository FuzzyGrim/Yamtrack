"""Gather the entries of one anime (seasons, films, specials) under its first show.

MyAnimeList lists every season, film, OVA and special as its own entry. This
reads MAL's relations, builds one group per anime, and links the parts to the
group's first show: later TV entries become seasons, films become movies and
everything else becomes a special. Only the user's tracked entries are linked;
untracked entries are walked through to find who belongs together.
"""

import logging
from collections import defaultdict, deque

from django.conf import settings
from django.core.cache import cache

from app.models import Anime, AnimeLink, Item, MediaTypes, Sources

logger = logging.getLogger(__name__)

# Relations that mean "same anime". Spin-offs, characters and alternative
# versions are left out so unrelated shows are not pulled together.
SAME = {
    "prequel",
    "sequel",
    "side_story",
    "parent_story",
    "summary",
    "full_story",
    "alternative_setting",
}
SERIES = {"prequel", "sequel"}
SEASON_KINDS = {"tv", "ona"}  # a Netflix-style ONA can be a full season
MAX_NODES = 80  # per anime, so a huge universe cannot run away
URL = "https://api.myanimelist.net/v2/anime/{}"
FIELDS = "title,start_date,media_type,related_anime"
DAY = 86400


def node(mal_id):
    """Return {id, title, start, kind, edges} for one MAL anime, cached."""
    from app.providers import services  # noqa: PLC0415

    key = f"franchise_{mal_id}"  # cache key kept from the first dry run
    data = cache.get(key)
    if data is None:
        response = services.api_request(
            Sources.MAL.value,
            "GET",
            URL.format(mal_id),
            params={"fields": FIELDS},
            headers={"X-MAL-CLIENT-ID": settings.MAL_API},
        )
        data = {
            "id": str(mal_id),
            "title": response.get("title", ""),
            "start": response.get("start_date") or "9999",
            "kind": response.get("media_type", "unknown"),
            "edges": [
                (str(r["node"]["id"]), r.get("relation_type", ""))
                for r in response.get("related_anime", [])
            ],
        }
        cache.set(key, data, 30 * DAY)
    return data


def component(seed, fetch=node):
    """Return the nodes joined to seed by same-anime relations, seed first."""
    seen = {seed: fetch(seed)}
    queue = deque([seed])
    while queue and len(seen) < MAX_NODES:
        current = seen[queue.popleft()]
        for other, relation in current["edges"]:
            if relation not in SAME or other in seen:
                continue
            try:
                seen[other] = fetch(other)
            except Exception:  # noqa: BLE001
                logger.warning("No MAL data for %s", other)  # keep going
                continue
            queue.append(other)
    return seen


def plan(tracked, fetch=node):
    """Return {root_id: [(child_id, kind, number)]} for tracked MAL ids.

    The root is the earliest TV entry (else the earliest entry) of its group.
    """
    groups = []
    claimed = set()
    for mal_id in sorted(tracked):
        if mal_id in claimed:
            continue
        nodes = component(mal_id, fetch)
        ours = {i: n for i, n in nodes.items() if i in tracked}
        claimed |= set(ours)
        if len(ours) > 1:
            groups.append((nodes, ours))
    out = {}
    for nodes, ours in groups:
        order = sorted(ours.values(), key=lambda n: (n["start"], int(n["id"])))
        shows = [n for n in order if n["kind"] in SEASON_KINDS]
        if shows:  # films and OVAs alone are separate works, not one show
            out[shows[0]["id"]] = _rows(order, shows[0]["id"], _linked(nodes))
    return out


def _rows(order, root_id, series_ids):
    """Return [(child_id, kind, number)] for every entry of the group but the root."""
    kids = defaultdict(list)
    for n in order:
        if n["id"] == root_id:
            continue
        if n["kind"] == "movie":
            kids["movie"].append(n["id"])
        elif n["kind"] in SEASON_KINDS and n["id"] in series_ids:
            kids["season"].append(n["id"])
        else:
            kids["special"].append(n["id"])
    rows = []
    for kind, ids in kids.items():
        first = 2 if kind == "season" else 1
        rows += [(cid, kind, first + i) for i, cid in enumerate(ids)]
    return rows


def _linked(nodes):
    """Ids with a prequel or sequel edge to or from another node of the group."""
    found = set()
    for mal_id, data in nodes.items():
        for other, relation in data["edges"]:
            if relation in SERIES and other in nodes:
                found |= {mal_id, other}
    return found


def apply(user, rows_by_root, *, dry=False):
    """Create the AnimeLink rows; never move an entry you already placed by hand."""
    made = 0
    items = {
        i.media_id: i
        for i in Item.objects.filter(
            media_type=MediaTypes.ANIME.value,
            source=Sources.MAL.value,
            anime__user=user,
        )
    }
    placed = set(AnimeLink.objects.filter(user=user).values_list("child_id", flat=True))
    parents = set(
        AnimeLink.objects.filter(user=user).values_list("parent_id", flat=True)
    )
    for root_id, rows in rows_by_root.items():
        root = items.get(root_id)
        if root is None or root.pk in placed:
            continue
        for child_id, kind, number in rows:
            child = items.get(child_id)
            if child is None or child.pk in placed or child.pk in parents:
                continue
            made += 1
            if not dry:
                AnimeLink.objects.create(
                    user=user, parent=root, child=child, kind=kind, number=number
                )
    return made


def run(user, *, dry=False, fetch=node):
    """Plan and (unless dry) apply the grouping for one user. Returns the plan."""
    tracked = set(
        Anime.objects.filter(user=user, item__source=Sources.MAL.value).values_list(
            "item__media_id", flat=True
        )
    )
    rows = plan({str(t) for t in tracked}, fetch)
    apply(user, rows, dry=dry)
    return rows
