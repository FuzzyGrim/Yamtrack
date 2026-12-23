"""Games playing now: an open push endpoint for any source, and Steam.

Anyone can build a source: POST JSON to /ml/games/playing with the same
`Authorization: Token ...` header the ListenBrainz endpoint uses. Fields: title
(required), source (your tool's name), details, state, image (URL), started_at
(epoch seconds) and stopped (true to clear). Send it again every 30 seconds;
a game that stops reporting disappears after 90 seconds.
"""

import json
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from app.models import Game
from listens import playtime
from listens.api import _error, _user
from listens.models import NowPlaying

HEARTBEAT = 90
GAME = "game"


def _label(body):
    source = str(body.get("source") or "Game").strip()[:60] or "Game"
    return f"game:{source}"


@login_not_required
@csrf_exempt
@require_POST
def playing(request):
    """Store, refresh or clear the game a source says is running."""
    user = _user(request)
    if user is None:
        return _error(401, "Invalid authorization token.")
    try:
        body = json.loads(request.body)
        title = str(body["title"]).strip()[:300] if not body.get("stopped") else ""
    except (ValueError, KeyError, TypeError, AttributeError):
        return _error(400, "Invalid JSON: needs a title.")
    label = _label(body)
    now = timezone.now()
    # Sessions whose watcher went quiet count up to their last heartbeat.
    ended = playtime.close_stale(user, label, now - timedelta(seconds=HEARTBEAT))
    row = NowPlaying.objects.filter(user=user, source=label).first()
    if body.get("stopped"):
        if row:
            playtime.close(row, now)
        return JsonResponse({"status": "ok"})
    if not title:
        return _error(400, "Invalid JSON: needs a title.")
    if row and row.track != title:
        ended = playtime.close(row, now)
        row = None
    started = now
    stamp = body.get("started_at")
    if isinstance(stamp, int | float) and 0 < stamp < started.timestamp() + 60:
        started = datetime.fromtimestamp(stamp, tz=UTC)
    if row and not stamp:
        started = row.started_at  # same game, only a heartbeat
    if ended:
        started = max(started, ended)  # never count the same minutes twice
    details = " - ".join(
        str(body.get(k) or "") for k in ("details", "state") if body.get(k)
    )
    NowPlaying.objects.update_or_create(
        user=user,
        source=label,
        defaults={
            "artist": str(body.get("image") or "")[:500],
            "track": title,
            "release": details[:500],
            "track_ms": None,
            "client": GAME,
            "started_at": started,
        },
    )
    return JsonResponse({"status": "ok"})


@login_not_required
@require_GET
def titles(request):
    """List the games you track, so a watcher can recognise them by themselves."""
    user = _user(request)
    if user is None:
        return _error(401, "Invalid authorization token.")
    names = Game.objects.filter(user=user).values_list("item__title", flat=True)
    return JsonResponse({"titles": sorted(set(names))})


def alive(row):
    """Tell if a game row still gets heartbeats from its source."""
    return (timezone.now() - row.updated_at).total_seconds() < HEARTBEAT


def _cover(user, title):
    """Return the cover of the game you track under this name, or an empty string."""
    game = (
        Game.objects.filter(user=user, item__title__iexact=title).first()
        or Game.objects.filter(user=user, item__title__istartswith=title).first()
    )
    image = game.item.image if game else ""
    if image and image != settings.IMG_NONE:
        return image
    from catalog import art  # noqa: PLC0415

    return art.grid_url(title)  # untracked game: look its picture up


def item(row, user=None):
    """Shape a game row as a playing-now item."""
    return {
        "kind": GAME,
        "title": row.track,
        "sub": row.release,
        "artist": "",
        "album": "",
        "source": row.source.removeprefix("game:") or "Game",
        "via": "",
        "elapsed": max(0, int((timezone.now() - row.started_at).total_seconds())),
        "total": None,
        "playing": True,
        "owner": "",
        "art": row.artist or (_cover(user, row.track) if user else ""),
        "track_id": None,
        "key": f"game {row.track}".lower(),
    }
