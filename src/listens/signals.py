"""Send a newly loved song to Last.fm when you chose that."""

from django.db import transaction
from django.db.models.signals import post_save

from integrations.models import SyncSettings
from listens import tasks
from listens.models import Take


def take_saved(sender, instance, **kwargs):  # noqa: ARG001
    """Queue the love; loving twice is harmless on Last.fm."""
    if kwargs.get("raw") or not (instance.loved and instance.track_id):
        return
    if SyncSettings.objects.filter(user_id=instance.user_id, lastfm_love=True).exists():
        transaction.on_commit(lambda: tasks.love_on_lastfm_job.delay(instance.pk))


def connect():
    """Attach the receiver."""
    post_save.connect(take_saved, sender=Take, dispatch_uid="ml_lastfm_love")
