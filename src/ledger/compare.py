"""Compare Yamtrack's rows with the ledger copy (ADR-19: a mismatch blocks a move)."""

from app.models import TV, Anime, BoardGame, Book, Comic, Game, Manga, Movie
from ledger.models import Progress

TOP_MODELS = [TV, Anime, Manga, Movie, Game, Book, Comic, BoardGame]


def _count(rows):
    counts = {}
    for row in rows:
        key = (row["user"], row["status"])
        counts[key] = counts.get(key, 0) + 1
    return counts


def compare():
    """Return totals from both sides and the (user, status) pairs that differ."""
    yam = {}
    for model in TOP_MODELS:
        for key, n in _count(model.objects.values("user", "status")).items():
            yam[key] = yam.get(key, 0) + n
    led = _count(Progress.objects.filter(mode="default").values("user", "status"))
    mismatches = [
        {
            "user": user,
            "status": status,
            "yamtrack": yam.get((user, status), 0),
            "ledger": led.get((user, status), 0),
        }
        for user, status in sorted(set(yam) | set(led))
        if yam.get((user, status), 0) != led.get((user, status), 0)
    ]
    return {
        "yamtrack": sum(yam.values()),
        "ledger": sum(led.values()),
        "mismatches": mismatches,
    }
