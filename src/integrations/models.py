"""Models for integrations."""

from django.conf import settings
from django.db import models


class ProviderKey(models.Model):
    """A provider key saved from the admin panel, Fernet-encrypted."""

    name = models.CharField(max_length=64, primary_key=True)
    value = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        """Return the setting name only."""
        return self.name


class Removed(models.Model):
    """A title you deleted by hand, so syncing does not bring it back."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey("app.Item", on_delete=models.CASCADE)
    removed_at = models.DateTimeField(auto_now=True)

    class Meta:
        """One row per title."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "item"], name="removed_once_per_title"
            )
        ]

    def __str__(self):
        """Return the title."""
        return str(self.item)

    @classmethod
    def remember(cls, user, item):
        """Note that the user deleted this title just now."""
        cls.objects.update_or_create(user=user, item=item)


class ImportRun(models.Model):
    """One import: what it added or changed, and enough to undo it."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source = models.CharField(max_length=40)
    mode = models.CharField(max_length=10)
    dry_run = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    warnings = models.TextField(blank=True, default="")
    created = models.JSONField(default=list, blank=True)  # [model, pk, title]
    changed = models.JSONField(default=list, blank=True)  # [model, pk, title]
    before = models.JSONField(default=list, blank=True)  # serialized old rows
    after = models.JSONField(default=dict, blank=True)  # "model:pk" -> new fields
    undone_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        """Newest first."""

        ordering = ["-created_at", "-pk"]

    def __str__(self):
        """Return the source and date."""
        return f"{self.source} {self.created_at:%Y-%m-%d}"


class WatchPrompt(models.Model):
    """A finished Jellyfin play waiting for someone to say who watched it."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=80)  # the Jellyfin item id
    title = models.CharField(max_length=300)
    payload = models.JSONField()
    watched_at = models.DateTimeField()

    class Meta:
        """Newest first; one open question per item."""

        ordering = ["-watched_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "key"], name="integrations_watchprompt_once"
            )
        ]

    def __str__(self):
        """Return the title."""
        return self.title


class SyncSettings(models.Model):
    """Opt-in choices for writing back to other services. Everything is off."""

    class Loved(models.TextChoices):
        """Which way loved songs travel between MediaLedger and Navidrome."""

        OFF = "off", "Off"
        PULL = "pull", "Navidrome to MediaLedger"
        PUSH = "push", "MediaLedger to Navidrome"
        BOTH = "both", "Both ways"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sync_settings",
    )
    jellyfin_push = models.BooleanField(default=False)
    trakt_push = models.BooleanField(default=False)
    simkl_push = models.BooleanField(default=False)
    anilist_push = models.BooleanField(default=False)
    lastfm_love = models.BooleanField(default=False)
    navidrome_loved = models.CharField(max_length=4, choices=Loved, default=Loved.OFF)
    tokens = models.JSONField(default=dict, blank=True)  # service -> encrypted

    def __str__(self):
        """Return whose settings these are."""
        return f"sync settings of {self.user}"
