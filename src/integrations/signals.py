"""Push saved watches and remember deletions. Bulk imports send no signals."""

from django.apps import apps
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from simple_history.models import HistoricalRecords

from app.models import Anime, Episode, MediaTypes, Movie, Status
from integrations import push
from integrations.models import Removed, SyncSettings


def _queue(user_id, kind, pk):
    prefs = SyncSettings.objects.filter(user_id=user_id).first()
    if prefs and push.targets(prefs, kind):
        transaction.on_commit(lambda: push.push_watched.delay(kind, pk))


def movie_saved(sender, instance, created, **kwargs):  # noqa: ARG001
    """Push a movie when it becomes completed."""
    if kwargs.get("raw") or instance.status != Status.COMPLETED.value:
        return
    if created or instance.tracker.has_changed("status"):
        _queue(instance.user_id, "movie", instance.pk)


def episode_saved(sender, instance, created, **kwargs):  # noqa: ARG001
    """Push a newly watched episode."""
    if created and not kwargs.get("raw"):
        _queue(instance.related_season.user_id, "episode", instance.pk)


def anime_saved(sender, instance, created, **kwargs):  # noqa: ARG001
    """Push an anime when its status, progress or score changes."""
    if kwargs.get("raw"):
        return
    changed = any(
        instance.tracker.has_changed(f) for f in ("status", "progress", "score")
    )
    if created or changed:
        _queue(instance.user_id, "anime", instance.pk)


def deleted_by_hand(sender, instance, origin=None, **kwargs):  # noqa: ARG001
    """Note what you delete yourself, however you do it, so no sync restores it."""
    request = getattr(HistoricalRecords.context, "request", None)
    if request is None or not request.user.is_authenticated:
        return  # a sync, job or webhook
    if getattr(origin, "model", type(origin)) is not sender:
        return  # gone along with its show, title or account
    Removed.remember(request.user, instance.item)


def tracked_again(sender, instance, created, **kwargs):
    """Forget a removal once the title is tracked again."""
    if not created or kwargs.get("raw"):
        return
    user_id = instance.related_season.user_id if sender is Episode else instance.user_id
    Removed.objects.filter(user_id=user_id, item_id=instance.item_id).delete()


def connect():
    """Attach the receivers."""
    for kind in MediaTypes.values:
        model = apps.get_model("app", kind)
        post_delete.connect(
            deleted_by_hand, sender=model, dispatch_uid=f"ml_removed_{kind}"
        )
        post_save.connect(
            tracked_again, sender=model, dispatch_uid=f"ml_tracked_{kind}"
        )
    post_save.connect(movie_saved, sender=Movie, dispatch_uid="ml_push_movie")
    post_save.connect(episode_saved, sender=Episode, dispatch_uid="ml_push_episode")
    post_save.connect(anime_saved, sender=Anime, dispatch_uid="ml_push_anime")
