"""Approvals and audit for out-of-process plugins."""

# ruff: noqa: DJ008
from django.conf import settings
from django.db import models


class PluginGrant(models.Model):
    """The user allowed this exact plugin version to receive these credential fields."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    plugin_id = models.CharField(max_length=60)
    version = models.CharField(max_length=30)
    fields = models.JSONField(default=list)
    approved_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class PluginAudit(models.Model):
    """Append-only record of approvals, revocations, runs and refusals."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    plugin_id = models.CharField(max_length=60)
    version = models.CharField(max_length=30)
    action = models.CharField(max_length=20)
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        ordering = ["-created_at", "-id"]
