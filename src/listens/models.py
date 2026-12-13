"""The listen ledger: one row per time you heard a track, many sources per row."""

from django.conf import settings
from django.db import models


class Listen(models.Model):
    """One listen. Several sources can confirm it through ListenSource rows."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    listened_at = models.DateTimeField(db_index=True)
    artist = models.TextField()
    track = models.TextField()
    release = models.TextField(blank=True, default="")
    recording_mbid = models.CharField(max_length=36, blank=True, default="")
    name_key = models.CharField(max_length=300, db_index=True)
    track_ms = models.PositiveIntegerField(null=True, blank=True)
    played_ms = models.PositiveIntegerField(null=True, blank=True)
    client = models.CharField(max_length=80, blank=True, default="")
    raw = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        """Newest first; the common query is by user and time."""

        ordering = ["-listened_at"]
        indexes = [models.Index(fields=["user", "listened_at"])]

    def __str__(self):
        """Return artist and track."""
        return f"{self.artist} - {self.track}"


class ListenSource(models.Model):
    """Where a listen was seen. (source, source_ref) is unique."""

    listen = models.ForeignKey(Listen, on_delete=models.CASCADE, related_name="sources")
    source = models.CharField(max_length=80)
    source_ref = models.CharField(max_length=200)

    class Meta:
        """One row per (source, ref), so an import can be repeated safely."""

        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_ref"], name="listens_source_unique"
            )
        ]

    def __str__(self):
        """Return the source and its reference."""
        return f"{self.source}:{self.source_ref}"
