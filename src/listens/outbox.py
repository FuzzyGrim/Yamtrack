"""Send new plays on to Last.fm and ListenBrainz, with retries.

Only fresh plays from live sources are queued, only for the account the server's
credentials belong to, and never back to where a play came from. Nothing is
backfilled.
"""

import hashlib
import logging
import threading
from datetime import timedelta

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from listens.accounts import sync_user
from listens.models import Outbound

logger = logging.getLogger(__name__)

LASTFM_URL = "https://ws.audioscrobbler.com/2.0/"
LISTENBRAINZ, LASTFM = "listenbrainz", "lastfm"
NAMES = {LASTFM: "Last.fm", LISTENBRAINZ: "ListenBrainz"}
FRESH = timedelta(days=2)
MAX_TRIES = 10
BATCH = {LASTFM: 50, LISTENBRAINZ: 100}
TIMEOUT = 15
_sending = threading.Lock()


def configured(service):
    """Return whether this server can send to a service."""
    if service == LISTENBRAINZ:
        return bool(settings.LISTENBRAINZ_TOKEN)
    return bool(
        settings.LASTFM_API_KEY
        and settings.LASTFM_SECRET
        and settings.LASTFM_SESSION_KEY
    )


def targets(source, client):
    """Return the services a play from this source should be sent to."""
    live = source.startswith("submit:") or source in settings.ML_SCROBBLE_SOURCES
    if not live:
        return []
    origin = f"{source} {client}".lower()
    found = []
    for service in settings.ML_SCROBBLE_TO:
        skip = settings.ML_SCROBBLE_SKIP.get(service, [])
        if (
            service in NAMES
            and configured(service)
            and service not in origin
            and not any(word.lower() in origin for word in skip)
        ):
            found.append(service)
    return found


def queue(listen, source):
    """Queue a new listen for every service that should get it."""
    if listen.listened_at < timezone.now() - FRESH:
        return
    services = targets(source, listen.client)
    if not services:
        return
    owner = sync_user()
    if owner is None or owner.pk != listen.user_id:
        return
    for service in services:
        Outbound.objects.get_or_create(listen=listen, service=service)
    transaction.on_commit(_kick)


def _kick():
    from listens.tasks import send_scrobbles_job  # noqa: PLC0415

    send_scrobbles_job.delay()


def summary(user):
    """Return one row per service for the Connections page."""
    rows = []
    for service, name in NAMES.items():
        mine = Outbound.objects.filter(listen__user=user, service=service)
        waiting = mine.filter(sent_at=None, tries__lt=MAX_TRIES)
        rows.append(
            {
                "name": name,
                "on": configured(service) and service in settings.ML_SCROBBLE_TO,
                "sent": mine.exclude(sent_at=None).count(),
                "waiting": waiting.count(),
                "failed": mine.filter(sent_at=None, tries__gte=MAX_TRIES).count(),
                "error": waiting.exclude(error="")
                .values_list("error", flat=True)
                .first()
                or "",
            }
        )
    return rows


def send():
    """Send what is due. Returns {service: number sent}."""
    if not _sending.acquire(blocking=False):
        return {}
    try:
        sent = {}
        for service, post in ((LASTFM, _lastfm), (LISTENBRAINZ, _listenbrainz)):
            if not configured(service):
                continue
            rows = list(
                Outbound.objects.filter(
                    service=service,
                    sent_at=None,
                    tries__lt=MAX_TRIES,
                    next_try__lte=timezone.now(),
                    listen__deleted_at=None,
                )
                .select_related("listen")
                .order_by("listen__listened_at")[: BATCH[service]]
            )
            if rows:
                sent[service] = _deliver(rows, post)
        return sent
    finally:
        _sending.release()


def _deliver(rows, post):
    """Post one batch and note the outcome on each row."""
    try:
        error = post([row.listen for row in rows])
    except (requests.RequestException, ValueError) as failure:
        # only the type: a message could carry the request, which holds keys
        error = type(failure).__name__
    now = timezone.now()
    for row in rows:
        if error:
            row.tries += 1
            row.error = error[:200]
            row.next_try = now + timedelta(minutes=min(2**row.tries, 360))
        else:
            row.sent_at, row.error = now, ""
    Outbound.objects.bulk_update(rows, ["tries", "error", "next_try", "sent_at"])
    if error:
        logger.warning("Scrobble to %s failed: %s", rows[0].service, error)
        return 0
    return len(rows)


def _listenbrainz(listens):
    """Submit a batch; return "" when ListenBrainz said ok, else why not."""
    payload = []
    for listen in listens:
        info = {"submission_client": "MediaLedger"}
        if listen.track_ms:
            info["duration_ms"] = listen.track_ms
        if listen.recording_mbid:
            info["recording_mbid"] = listen.recording_mbid
        meta = {
            "artist_name": listen.artist,
            "track_name": listen.track,
            "additional_info": info,
        }
        if listen.release:
            meta["release_name"] = listen.release
        payload.append(
            {
                "listened_at": int(listen.listened_at.timestamp()),
                "track_metadata": meta,
            }
        )
    reply = requests.post(
        f"{settings.LISTENBRAINZ_URL.rstrip('/')}/1/submit-listens",
        json={"listen_type": "import", "payload": payload},
        headers={
            "Authorization": f"Token {settings.LISTENBRAINZ_TOKEN}",
            "User-Agent": "MediaLedger",
            "Accept": "application/json",
        },
        timeout=TIMEOUT,
    )
    if not reply.ok:
        return f"HTTP {reply.status_code}"
    # a browser check page also answers 200, so the body has to say ok
    return "" if reply.json().get("status") == "ok" else "unexpected reply"


def sign(params):
    """Return Last.fm's api_sig for a set of parameters."""
    joined = "".join(f"{k}{params[k]}" for k in sorted(params) if k != "format")
    raw = joined + settings.LASTFM_SECRET
    return hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()


def lastfm_call(params):
    """POST one signed Last.fm call and return the decoded reply."""
    body = {**params, "api_key": settings.LASTFM_API_KEY}
    body["api_sig"] = sign(body)
    body["format"] = "json"
    reply = requests.post(
        LASTFM_URL,
        data=body,
        headers={"User-Agent": "MediaLedger"},
        timeout=TIMEOUT,
    )
    return reply.json()


def _lastfm(listens):
    """Scrobble a batch; return "" when Last.fm accepted it, else why not."""
    params = {"method": "track.scrobble", "sk": settings.LASTFM_SESSION_KEY}
    for index, listen in enumerate(listens):
        fields = {
            "artist": listen.artist,
            "track": listen.track,
            "timestamp": int(listen.listened_at.timestamp()),
            "album": listen.release,
            "duration": (listen.track_ms or 0) // 1000,
        }
        for name, value in fields.items():
            if value:
                params[f"{name}[{index}]"] = value
    data = lastfm_call(params)
    if "scrobbles" in data:
        return ""
    return f"Last.fm error {data.get('error', '?')}"
