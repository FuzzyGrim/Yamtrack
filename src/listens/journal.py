"""Music for the journal feed: one entry per day summarising what you listened to."""

from django.db.models import Count, Max
from django.db.models.functions import TruncDate
from django.utils import timezone

from listens.models import Listen, Note

ALBUMS_SHOWN = 5


def music_entries(user, since=None, until=None):
    """Return one journal entry per day with listens in [since, until)."""
    rows = Listen.objects.filter(user=user, deleted_at__isnull=True)
    if since is not None:
        rows = rows.filter(listened_at__gte=since)
    if until is not None:
        rows = rows.filter(listened_at__lt=until)
    zone = timezone.get_current_timezone()
    grouped = (
        rows.annotate(day=TruncDate("listened_at", tzinfo=zone))
        .values("day", "artist", "release")
        .annotate(n=Count("id"), last=Max("listened_at"))
        .order_by("day", "-n")
    )
    days = {}
    for row in grouped:
        day = days.setdefault(
            row["day"], {"count": 0, "last": row["last"], "albums": []}
        )
        day["count"] += row["n"]
        day["last"] = max(day["last"], row["last"])
        day["albums"].append(
            {"artist": row["artist"], "release": row["release"], "n": row["n"]}
        )
    notes = {}
    for note in (
        Note.objects.filter(user=user)
        .exclude(text="", reaction="")
        .select_related("track")
    ):
        notes.setdefault(timezone.localtime(note.created_at).date(), []).append(note)
    entries = []
    for day, data in days.items():
        shown = sorted(data["albums"], key=lambda a: -a["n"])
        entries.append(
            {
                "id": day.isoformat(),
                "date": data["last"],
                "media_type": "music",
                "item": None,
                "changes": [],
                "accent": "default",
                "kind": "activity",
                "music": {
                    "notes": notes.get(day, []),
                    "count": data["count"],
                    "albums": shown[:ALBUMS_SHOWN],
                    "more": max(0, len(shown) - ALBUMS_SHOWN),
                },
            }
        )
    return entries


def merge(entries, user, since=None, until=None):
    """Return entries plus music entries, newest first."""
    merged = [*entries, *music_entries(user, since, until)]
    merged.sort(key=lambda e: e["date"], reverse=True)
    return merged
