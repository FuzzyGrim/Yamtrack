"""Last.fm-compatible submit API (auth.getMobileSession, track.* writes).

In the client, give any API key and secret, your username, and a MediaLedger API
key with listens:submit as the password. The session key handed back is that API
key, so api_sig is not checked: there is no shared secret to check it against.
"""

import json
from xml.sax.saxutils import escape

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apikeys.auth import resolve_key
from listens import now, parsers, relay
from listens.ingest import record

MAX_BATCH = 50  # Last.fm's own limit
FAILED, INVALID, BAD_SESSION = 4, 6, 9
BAD_METHOD = 3


def _xml(name, value):
    """Render a dict/list/text as Last.fm style XML."""
    if isinstance(value, list):
        return "".join(_xml(name, item) for item in value)
    if not isinstance(value, dict):
        return f"<{name}>{escape(str(value))}</{name}>"
    attrs = "".join(f' {k}="{v}"' for k, v in value.get("@attr", {}).items())
    inner = "".join(_xml(k, v) for k, v in value.items() if k != "@attr")
    return f"<{name}{attrs}>{inner}</{name}>"


def _reply(request, data, status=200):
    if (request.POST.get("format") or request.GET.get("format")) == "json":
        return JsonResponse(data, status=status)
    body = "".join(_xml(k, v) for k, v in data.items())
    state = "ok" if status == HttpResponse.status_code else "failed"
    return HttpResponse(
        f'<?xml version="1.0" encoding="utf-8"?><lfm status="{state}">{body}</lfm>',
        status=status,
        content_type="text/xml; charset=utf-8",
    )


def _error(request, code, message):
    status = 400 if code in (BAD_METHOD, INVALID) else 403
    if request.POST.get("format") == "json":
        return JsonResponse({"error": code, "message": message}, status=status)
    return _reply(
        request, {"error": {"@attr": {"code": code}, "message": message}}, status
    )


def _caller(raw):
    """Return the Caller when raw is a key that may submit listens."""
    caller = resolve_key(raw)
    if caller is None or "listens:submit" not in caller.scopes:
        return None
    return caller


def _tracks(post):
    """Return the submitted tracks, from either plain or indexed parameters."""
    suffixes = [f"[{i}]" for i in range(MAX_BATCH + 1) if f"track[{i}]" in post]
    return [
        {
            name: post.get(name + suffix, "")
            for name in ("artist", "track", "album", "mbid", "timestamp", "duration")
        }
        for suffix in suffixes or [""]
    ]


def _listenbrainz(track):
    """Shape a track as a ListenBrainz listen, for now playing and the relay."""
    info = {}
    if track["duration"].isdigit():
        info["duration"] = int(track["duration"])
    if track["mbid"]:
        info["recording_mbid"] = track["mbid"]
    return {
        "track_metadata": {
            "artist_name": track["artist"],
            "track_name": track["track"],
            "release_name": track["album"],
            "additional_info": info,
        }
    }


def _parse(track):
    """Return ingest arguments for one scrobble, or None when it is unusable."""
    try:
        row = parsers.lastfm(
            {
                "artist": {"#text": track["artist"]},
                "name": track["track"],
                "album": {"#text": track["album"]},
                "mbid": track["mbid"],
                "date": {"uts": track["timestamp"]},
            }
        )
    except ValueError:
        return None
    if row and track["duration"].isdigit():
        row["track_ms"] = min(int(track["duration"]), 86_400) * 1000
    return row


def _scrobble(request, user, client):
    tracks = _tracks(request.POST)
    if len(tracks) > MAX_BATCH:
        return _error(request, INVALID, f"At most {MAX_BATCH} scrobbles per request.")
    accepted, results = 0, []
    for track in tracks:
        row = _parse(track)
        if row:
            record(user, f"submit:{client}", **row, client=client)
            accepted += 1
        results.append(
            {
                "artist": track["artist"],
                "track": track["track"],
                "timestamp": track["timestamp"],
                "ignoredMessage": {"@attr": {"code": 0 if row else 1}},
            }
        )
    counts = {"accepted": accepted, "ignored": len(tracks) - accepted}
    return _reply(request, {"scrobbles": {"@attr": counts, "scrobble": results}})


@login_not_required
@csrf_exempt
@require_POST
def api(request):  # noqa: PLR0911
    """Dispatch one Last.fm API call."""
    method = request.POST.get("method", "").lower()
    if method == "auth.getmobilesession":
        caller = _caller(request.POST.get("password", ""))
        name = request.POST.get("username", "")
        if caller is None or name.lower() != caller.user.username.lower():
            return _error(request, FAILED, "Use your username and an API key.")
        session = {
            "name": caller.user.username,
            "key": request.POST["password"],
            "subscriber": 0,
        }
        return _reply(request, {"session": session})
    if method not in ("track.scrobble", "track.updatenowplaying"):
        return _error(request, BAD_METHOD, "Invalid method.")
    caller = _caller(request.POST.get("sk", ""))
    if caller is None:
        return _error(request, BAD_SESSION, "Invalid session key.")
    client = request.headers.get("User-Agent", "")[:60]
    if method == "track.scrobble":
        return _scrobble(request, caller.user, client)
    track = _tracks(request.POST)[0]
    item = _listenbrainz(track)
    if now.store(caller.user, [item], client) is None:
        return _error(request, INVALID, "Needs artist and track.")
    relay.forward(
        caller.user,
        json.dumps({"listen_type": "playing_now", "payload": [item]}).encode(),
    )
    playing = {"artist": track["artist"], "track": track["track"]}
    return _reply(request, {"nowplaying": playing})
