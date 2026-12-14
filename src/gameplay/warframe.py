"""Warframe profile import."""

import re
from datetime import UTC, datetime
from decimal import Decimal

from django.utils import timezone

from gameplay.models import GameIdentity, RankSnapshot, Run

# Warframe marks the platform with private-use glyphs after the name.
PRIVATE_USE = re.compile(f"[{chr(0xE000)}-{chr(0xF8FF)}]")


def warframe(user, work, data, today=None):
    """Store a Warframe profile viewing JSON: identity, mastery snapshot, totals.

    Each import adds one rank snapshot per day, so the mastery curve builds up.
    """
    today = today or timezone.localdate()
    result = (data.get("Results") or [{}])[0]
    stats = data.get("Stats") or {}
    names = result.get("PlatformNames") or result.get("DisplayName") or [""]
    handle = PRIVATE_USE.sub("", names[0] if isinstance(names, list) else names)
    level = result.get("PlayerLevel", stats.get("PlayerLevel"))
    if not handle or not isinstance(level, int):
        msg = "Not a Warframe profile: no name or PlayerLevel"
        raise ValueError(msg)
    identity, _ = GameIdentity.objects.get_or_create(
        user=user, work=work, platform="warframe", handle=handle
    )
    RankSnapshot.objects.update_or_create(
        identity=identity,
        label="Mastery Rank",
        taken_on=today,
        defaults={"rank": level, "source": "warframe"},
    )
    seconds = stats.get("TimePlayedSec")
    hours = Decimal(str(round(seconds / 3600, 1))) if seconds else None
    summary = {
        key: stats[key]
        for key in ("MissionsCompleted", "MissionsFailed", "Deaths", "PickupCount")
        if key in stats
    }
    summary["Missions"] = len(result.get("Missions") or [])
    summary["Affiliations"] = len(result.get("Affiliations") or [])
    created = ((result.get("Created") or {}).get("$date") or {}).get("$numberLong")
    started = (
        datetime.fromtimestamp(int(created) / 1000, UTC).date() if created else None
    )
    Run.objects.update_or_create(
        user=user,
        source="warframe",
        source_ref="profile",
        defaults={
            "work": work,
            "label": "Warframe account",
            "started_on": started,
            "hours": hours,
            "summary": summary,
        },
    )
    return {"handle": handle, "mastery_rank": level, "hours": hours}
