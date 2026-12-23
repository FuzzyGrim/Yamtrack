"""Queue a push when a watch is saved. Bulk imports send no signals."""

from django.db import transaction
from django.db.models.signals import post_save

from app.models import Anime, Episode, Movie, Status
from integrations import push
from integrations.models import SyncSettings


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


def connect():
    """Attach the receivers."""
    post_save.connect(movie_saved, sender=Movie, dispatch_uid="ml_push_movie")
    post_save.connect(episode_saved, sender=Episode, dispatch_uid="ml_push_episode")
    post_save.connect(anime_saved, sender=Anime, dispatch_uid="ml_push_anime")
