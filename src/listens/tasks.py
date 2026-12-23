"""Background job: pull new Last.fm scrobbles."""

from django.conf import settings
from django.db.models import Max

from config.jobs import shared_task
from listens import koito, live, outbox, relay
from listens.accounts import sync_user
from listens.importers import import_koito, sync_lastfm
from listens.models import Listen
from users.models import User


@shared_task(name="Send scrobbles")
def send_scrobbles_job():
    """Send queued plays to Last.fm and ListenBrainz."""
    return outbox.send() or None


@shared_task(name="Sync Last.fm")
def sync_lastfm_job():
    """Fetch scrobbles newer than the newest Last.fm one already stored."""
    user = sync_user()
    if user is None:
        return None
    newest = Listen.objects.filter(user=user, sources__source="lastfm").aggregate(
        t=Max("listened_at")
    )["t"]
    since = int(newest.timestamp()) + 1 if newest else None
    return sync_lastfm(user, settings.LASTFM_API_KEY, settings.LASTFM_USER, since)


@shared_task(name="Sync Navidrome listens")
def sync_navidrome_job():
    """Read new plays from Navidrome's own database (mounted read-only).

    With ML_NAVIDROME_USERS set, each account gets its own Navidrome plays.
    """
    if not settings.ML_NAVIDROME_DB or not User.objects.exists():
        return None
    records = koito.read_path(settings.ML_NAVIDROME_DB)
    mapping = live.parse_map(settings.ML_NAVIDROME_USERS)
    if not mapping:
        return import_koito(sync_user(), records)
    total = {}
    for user in User.objects.all():
        own = [dict(r) for r in records if live.mine(user, r.get("owner", ""), mapping)]
        for key, n in import_koito(user, own).items():
            total[key] = total.get(key, 0) + n
    return total


@shared_task(name="Sync Jellyfin history")
def sync_jellyfin_history_job():
    """Add what the Jellyfin account finished since the last run (no webhook needed)."""
    from integrations.imports import jellyfin  # noqa: PLC0415
    from integrations.imports.helpers import MediaImportError  # noqa: PLC0415

    done = {}
    for user in User.objects.order_by("id"):
        if not jellyfin.jellyfin_name(user):
            continue
        try:
            done[user.username] = jellyfin.importer("", user, "new", recent_days=2)
        except MediaImportError:
            continue
    return done or None


@shared_task(name="Sync loved songs")
def sync_loved_job():
    """Run each account's chosen loved-song direction with Navidrome."""
    from integrations.models import SyncSettings  # noqa: PLC0415
    from listens import navidrome_sync  # noqa: PLC0415

    done = {
        prefs.user.username: navidrome_sync.sync_loved(
            prefs.user, prefs.navidrome_loved
        )
        for prefs in SyncSettings.objects.exclude(navidrome_loved="off")
    }
    return done or None


@shared_task(name="Love on Last.fm")
def love_on_lastfm_job(take_id):
    """Send one newly loved song to Last.fm."""
    from listens.models import Take  # noqa: PLC0415

    take = (
        Take.objects.filter(pk=take_id, loved=True, track__isnull=False)
        .select_related("track")
        .first()
    )
    if take is None or not outbox.configured(outbox.LASTFM):
        return False
    reply = outbox.lastfm_call(
        {
            "method": "track.love",
            "sk": settings.LASTFM_SESSION_KEY,
            "artist": take.track.artist_text,
            "track": take.track.title,
        }
    )
    return "error" not in reply


@shared_task(name="Fill anime formats")
def fill_anime_formats_job():
    """Look up the format of newly added anime, a few per run to spare the MAL API."""
    from app import anime_format  # noqa: PLC0415

    return anime_format.fill(limit=20)


@shared_task(name="Sync ListenBrainz")
def sync_listenbrainz_job():
    """Fetch ListenBrainz listens newer than the newest one already stored."""
    user = sync_user()
    if user is None:
        return None
    newest = Listen.objects.filter(user=user, sources__source="listenbrainz").aggregate(
        t=Max("listened_at")
    )["t"]
    since = int(newest.timestamp()) if newest else None
    return relay.sync(
        user, settings.LISTENBRAINZ_USER, settings.LISTENBRAINZ_TOKEN, since
    )
