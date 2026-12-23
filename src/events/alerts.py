"""Notifications for things that happen: a title finished, a sync that stopped.

Delivery goes through the user's notification URLs (apprise), which include
plain webhooks such as json://host/path.
"""

from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_save
from django.utils import timezone
from django_celery_results.models import TaskResult

from app.models import MediaTypes, Status
from config.jobs import shared_task
from events.notifications import send_user_notification
from ledger.models import Progress
from listens import stats
from ownership.models import Entitlement

SYNC_JOBS = (
    "Sync Navidrome listens",
    "Sync Jellyfin history",
    "Sync Last.fm",
    "Sync ListenBrainz",
)
FAILURES = 3
QUIET_FOR = 60 * 60 * 24  # say it once a day
LEAVING_DAYS = 14
WEEK_SECONDS = 60 * 60 * 24 * 7


def _urls(user):
    return [url.strip() for url in user.notification_urls.splitlines() if url.strip()]


@shared_task(name="Notify completion")
def notify_completion(user_id, title, media_type):
    """Tell the owner's URLs that something was finished."""
    user = get_user_model().objects.filter(pk=user_id).first()
    if user and _urls(user):
        send_user_notification(
            user, _urls(user), "MediaLedger: finished", f"{title} ({media_type})"
        )


def on_completion(sender, instance, created, raw=False, **_kwargs):  # noqa: ARG001, FBT002
    """Queue a notification when an entry turns Completed."""
    if raw or instance.status != Status.COMPLETED.value:
        return
    if not created and not instance.tracker.has_changed("status"):
        return
    if not getattr(instance.user, "notify_on_completion", False):
        return
    args = (instance.user_id, instance.item.title, instance.item.media_type)
    transaction.on_commit(lambda: notify_completion.delay(*args))


def connect():
    """Listen on every media model that has its own status."""
    for media_type in MediaTypes.values:
        if media_type != MediaTypes.EPISODE.value:
            post_save.connect(
                on_completion,
                sender=apps.get_model("app", media_type),
                dispatch_uid=f"completion_{media_type}",
            )


@shared_task(name="Weekly music digest")
def weekly_digest():
    """Send last week's plays and top artists to those who asked."""
    sent = 0
    for user in get_user_model().objects.filter(weekly_digest=True):
        listens = stats.listens(user, stats.since_period("week"))
        total = listens.count()
        if not total or not _urls(user):
            continue
        top = ", ".join(
            f"{row['artist']} ({row['n']})" for row in stats.top_artists(listens, 5)
        )
        send_user_notification(
            user,
            _urls(user),
            "MediaLedger: your week",
            f"{total} plays. Most played: {top}",
        )
        sent += 1
    return sent or None


@shared_task(name="Evening check-in")
def evening_checkin():
    """Ask those who opted in when nothing of theirs was logged today."""
    today = timezone.localdate()
    asked = 0
    for user in get_user_model().objects.filter(evening_checkin=True):
        logged = stats.listens(user).filter(listened_at__date=today).exists() or any(
            apps.get_model("app", media_type)
            .objects.filter(user=user, created_at__date=today)
            .exists()
            for media_type in user.get_enabled_media_types()
        )
        if not logged and _urls(user):
            send_user_notification(
                user,
                _urls(user),
                "MediaLedger",
                "Did you watch, play or read anything today?",
            )
            asked += 1
    return asked or None


@shared_task(name="Leaving subscriptions")
def leaving_soon():
    """Say which subscription titles you have not finished are about to leave."""
    today = timezone.localdate()
    rows = Entitlement.objects.filter(
        kind=Entitlement.Kind.SUBSCRIPTION,
        leaves_on__range=(today, today + timedelta(days=LEAVING_DAYS)),
        user__release_notifications_enabled=True,
    ).select_related("user", "work")
    told = 0
    for row in rows:
        finished = Progress.objects.filter(
            user=row.user, work=row.work, status=Status.COMPLETED.value
        ).exists()
        key = f"leaving:{row.pk}:{row.leaves_on}"
        if finished or not _urls(row.user) or not cache.add(key, 1, WEEK_SECONDS):
            continue
        send_user_notification(
            row.user,
            _urls(row.user),
            "MediaLedger: leaving soon",
            f"{row.work.title} leaves {row.store} on {row.leaves_on:%d %b}",
        )
        told += 1
    return told or None


@shared_task(name="Check syncs")
def check_syncs():
    """Alert the administrators when a sync has failed several times in a row."""
    stopped = []
    for name in SYNC_JOBS:
        last = list(
            TaskResult.objects.filter(task_name=name, status__in=("SUCCESS", "FAILURE"))
            .order_by("-date_done")
            .values_list("status", flat=True)[:FAILURES]
        )
        if last == ["FAILURE"] * FAILURES and cache.add(
            f"sync_stopped:{name}", 1, QUIET_FOR
        ):
            stopped.append(name)
    if stopped:
        for user in get_user_model().objects.filter(is_superuser=True):
            if _urls(user):
                send_user_notification(
                    user,
                    _urls(user),
                    "MediaLedger: sync stopped",
                    ", ".join(stopped),
                )
    return stopped or None
