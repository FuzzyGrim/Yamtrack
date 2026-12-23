"""Fixtures and results for follows that carry a TheSportsDB id."""

import logging
from datetime import UTC

import requests
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from sports.models import Event, Follow

logger = logging.getLogger(__name__)

BASE = "https://www.thesportsdb.com/api/v1/json"
TIMEOUT = 8
PATHS = {
    Follow.Kind.COMPETITION: ("eventsnextleague.php", "eventspastleague.php"),
    Follow.Kind.TEAM: ("eventsnext.php", "eventslast.php"),
}


def fetch(path, ident):
    """Return the event dicts for one league or team (fixed host)."""
    resp = requests.get(
        f"{BASE}/{settings.SPORTSDB_KEY}/{path}",
        params={"id": ident},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get("events") or data.get("results") or []


def _store(follow, row):
    ref = str(row.get("idEvent") or "")
    stamp = row.get("strTimestamp") or (
        f"{row.get('dateEvent')}T{row.get('strTime') or '00:00:00'}"
    )
    try:
        starts = parse_datetime(stamp)
    except ValueError:
        starts = None
    if not ref or starts is None:
        return False
    if timezone.is_naive(starts):
        starts = timezone.make_aware(starts, timezone=UTC)
    people = []
    for side in ("Home", "Away"):
        # a followed team keeps the name it was followed by, so it still matches
        mine = (
            follow.kind == Follow.Kind.TEAM
            and str(row.get(f"id{side}Team")) == follow.sportsdb_id
        )
        name = follow.name if mine else row.get(f"str{side}Team")
        if name:
            people.append(name)
    competition = (
        follow.name
        if follow.kind == Follow.Kind.COMPETITION
        else row.get("strLeague") or ""
    )
    fields = {
        "title": (row.get("strEvent") or " v ".join(people) or ref)[:200],
        "competition": competition[:120],
        "season": (row.get("strSeason") or "")[:40],
        "venue": (row.get("strVenue") or "")[:200],
        "starts_at": starts,
        "participants": people,
    }
    sport = (row.get("strSport") or "")[:40]
    if sport:
        fields["sport"] = sport
        # the follow learns its sport from its first fixture, never overwritten
        Follow.objects.filter(
            kind=follow.kind, sportsdb_id=follow.sportsdb_id, sport=""
        ).update(sport=sport)
    home, away = row.get("intHomeScore"), row.get("intAwayScore")
    if home not in (None, "") and away not in (None, ""):
        fields["result"] = f"{home}-{away}"
    Event.objects.update_or_create(
        source="thesportsdb", source_ref=ref, defaults=fields
    )
    return True


def sync(fetcher=fetch):
    """Pull every followed id once; a failing source is logged and skipped."""
    stored = 0
    done = set()
    for follow in Follow.objects.exclude(sportsdb_id=""):
        if (follow.kind, follow.sportsdb_id) in done:
            continue
        done.add((follow.kind, follow.sportsdb_id))
        for path in PATHS[follow.kind]:
            try:
                rows = fetcher(path, follow.sportsdb_id)
                stored += sum(_store(follow, row) for row in rows)
            except (requests.RequestException, ValueError, AttributeError):
                logger.warning("Fixtures failed for %s (%s)", follow.name, path)
    return stored
