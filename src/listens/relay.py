"""Forward submissions to ListenBrainz, and pull history back from it.

Koito did the same job: Navidrome submits here, and the listens are relayed on to
the real ListenBrainz so that profile stays complete. The relay is best effort and
never blocks or fails the submission.
"""

import logging
import threading

import requests
from django.conf import settings

from listens.accounts import sync_user
from listens.importers import import_records

logger = logging.getLogger(__name__)

TIMEOUT = 15
PAGE = 100


def _post(body):
    try:
        reply = requests.post(
            f"{settings.LISTENBRAINZ_URL.rstrip('/')}/1/submit-listens",
            data=body,
            headers={
                "Authorization": f"Token {settings.LISTENBRAINZ_TOKEN}",
                "Content-Type": "application/json",
                "User-Agent": "MediaLedger",
            },
            timeout=TIMEOUT,
        )
        if not reply.ok:
            logger.warning("ListenBrainz relay refused: HTTP %s", reply.status_code)
    except requests.RequestException:
        logger.warning("ListenBrainz relay failed", exc_info=True)


def forward(user, body):
    """Pass "playing now" on in the background, for the account the token is for.

    Finished listens go through listens.outbox, which retries them.
    """
    if settings.LISTENBRAINZ_TOKEN and user == sync_user():
        threading.Thread(target=_post, args=(body,), daemon=True).start()


def sync(user, username, token, since=None, get=requests.get):
    """Pull listens newer than unix time since from ListenBrainz and record them.

    One call per page, oldest first (min_ts), 100 per page, as the API asks.
    """
    counts = {"read": 0, "new": 0, "merged": 0, "skipped": 0}
    cursor = since or 0
    while True:
        reply = get(
            f"{settings.LISTENBRAINZ_URL.rstrip('/')}/1/user/{username}/listens",
            params={"min_ts": cursor, "count": PAGE},
            headers={"Authorization": f"Token {token}", "User-Agent": "MediaLedger"},
            timeout=TIMEOUT,
        )
        reply.raise_for_status()
        listens = (reply.json().get("payload") or {}).get("listens") or []
        if not listens:
            return counts
        for key, value in import_records(user, listens).items():
            counts[key] += value
        newest = max(item.get("listened_at", 0) for item in listens)
        if newest <= cursor:
            return counts
        cursor = newest
