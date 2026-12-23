"""Turn a finished live game session into playtime on the game you track."""

import re

from app.models import Game
from listens.models import NowPlaying

MIN_SECONDS = 60
MAX_SECONDS = 24 * 3600


def _key(title):
    """Compare titles without the edition or punctuation."""
    return re.sub(r"[^a-z0-9]", "", re.split(r":| - ", title or "")[0].lower())


def close_stale(user, source, quiet):
    """Close sessions silent since before quiet; return when source's one ended."""
    ended = None
    rows = NowPlaying.objects.filter(user=user, client="game", updated_at__lt=quiet)
    for row in rows:
        end = close(row)
        ended = end if row.source == source else ended
    return ended


def close(row, end=None):
    """End a session: remove its row and add its minutes to the tracked game.

    Without an end time the last heartbeat counts. Returns that end time.
    """
    end = end or row.updated_at
    deleted, _ = NowPlaying.objects.filter(
        pk=row.pk, updated_at=row.updated_at
    ).delete()
    seconds = min((end - row.started_at).total_seconds(), MAX_SECONDS)
    key = _key(row.track)
    if not deleted or seconds < MIN_SECONDS or not key:
        return end
    others = NowPlaying.objects.filter(user=row.user, client=row.client)
    if any(_key(other.track) == key for other in others):
        return end  # a second source still reports it and will count it
    games = Game.objects.filter(user=row.user).select_related("item")
    for game in games.order_by("-created_at"):
        if key in (_key(game.item.title), _key(game.item.custom_title)):
            game.progress += round(seconds / 60)
            game._history_user = row.user  # the journal lists only your own rows
            game.save()
            break
    return end
