"""Achievements from files, Steam and RetroAchievements."""

import json
from datetime import UTC, datetime

import requests
from django.conf import settings

from gameplay.models import Achievement

TIMEOUT = 20
STEAM = "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/"
STEAM_GLOBAL = (
    "https://api.steampowered.com/ISteamUserStats/"
    "GetGlobalAchievementPercentagesForApp/v2/"
)
RETRO = "https://retroachievements.org/API/API_GetGameInfoAndUserProgress.php"


def _when(text):
    """Parse 'YYYY-MM-DD HH:MM:SS' (UTC) to an aware datetime, or None."""
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def achievements(user, work, rows, source):
    """Record achievement rows (dicts). Safe to repeat. Returns counts."""
    counts = {"read": 0, "new": 0, "updated": 0}
    for row in rows:
        name = str(row.get("name") or "").strip()
        ref = str(row.get("ref") or name)
        if not name:
            continue
        counts["read"] += 1
        _, created = Achievement.objects.update_or_create(
            user=user,
            work=work,
            source=source,
            source_ref=ref[:200],
            defaults={
                "name": name[:200],
                "description": str(row.get("description") or ""),
                "points": row.get("points"),
                "rarity": row.get("rarity"),
                "unlocked_at": row.get("unlocked_at"),
            },
        )
        counts["new" if created else "updated"] += 1
    return counts


def achievements_json(user, work, text, source="file"):
    """Import a JSON list of {name, description, unlocked_at, points, rarity}."""
    rows = json.loads(text)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        msg = "Expected a JSON list of achievements"
        raise ValueError(msg)
    for row in rows:
        stamp = row.get("unlocked_at")
        if isinstance(stamp, str):
            try:
                row["unlocked_at"] = datetime.fromisoformat(stamp)
            except ValueError:
                row["unlocked_at"] = None
    return achievements(user, work, rows, source)


def steam_rarity(appid, get=requests.get):
    """Return {achievement: percent of players}; empty when Steam will not say."""
    try:
        response = get(STEAM_GLOBAL, params={"gameid": appid}, timeout=TIMEOUT)
        response.raise_for_status()
        rows = response.json().get("achievementpercentages", {})
        return {
            a["name"]: round(float(a["percent"]), 2)
            for a in rows.get("achievements", [])
        }
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return {}


def steam_achievements(user, work, appid, steam_id, get=requests.get):
    """Fetch a game's achievements for a Steam user with the server's API key."""
    key = settings.STEAM_API_KEY
    if not key:
        msg = "STEAM_API_KEY is not set on the server"
        raise ValueError(msg)
    response = get(
        STEAM,
        params={"key": key, "steamid": steam_id, "appid": appid, "l": "english"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    stats = response.json().get("playerstats") or {}
    if not stats.get("success", True):
        msg = stats.get("error", "Steam returned no achievements")
        raise ValueError(msg)
    rarity = steam_rarity(appid, get)
    rows = [
        {
            "rarity": rarity.get(a.get("apiname")),
            "ref": a.get("apiname"),
            "name": a.get("name") or a.get("apiname"),
            "description": a.get("description", ""),
            "unlocked_at": (
                datetime.fromtimestamp(a["unlocktime"], UTC)
                if a.get("achieved") and a.get("unlocktime")
                else None
            ),
        }
        for a in stats.get("achievements", [])
    ]
    return achievements(user, work, rows, "steam")


def retro_achievements(user, work, game_id, username, api_key, get=requests.get):
    """Fetch a RetroAchievements game with the user's progress (per-user key)."""
    response = get(
        RETRO,
        params={"y": api_key, "u": username, "g": game_id},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    body = response.json()
    rows = [
        {
            "ref": str(a.get("ID")),
            "name": a.get("Title"),
            "description": a.get("Description", ""),
            "points": a.get("Points"),
            "rarity": (
                round(100 * a["NumAwarded"] / body["NumDistinctPlayers"], 2)
                if a.get("NumAwarded") and body.get("NumDistinctPlayers")
                else None
            ),
            "unlocked_at": _when(a.get("DateEarned")),
        }
        for a in (body.get("Achievements") or {}).values()
    ]
    return achievements(user, work, rows, "retroachievements")
