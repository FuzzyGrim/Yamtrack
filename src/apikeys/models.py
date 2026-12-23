"""API keys: user, name, scopes, expiry. Only a secret hash is stored."""

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apikeys.scopes import DEFAULT_SCOPES

KEY_PREFIX = "mlk_"
TOUCH_INTERVAL = timedelta(seconds=60)  # last_used_at is written at most this often


def _hash(secret):
    """Return the sha256 hex digest of a key secret."""
    return hashlib.sha256(secret.encode()).hexdigest()


class ApiKey(models.Model):
    """A scoped API key. The plaintext is returned once by issue() and never stored."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_keys"
    )
    name = models.CharField(max_length=80)
    key_id = models.CharField(max_length=8, unique=True, db_index=True)
    secret_hash = models.CharField(max_length=64)
    scopes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        """Show the public key id and name."""
        return f"{self.key_id} ({self.name})"

    @classmethod
    def issue(cls, user, name, scopes=DEFAULT_SCOPES, expires_at=None):
        """Create a key; return (key, plaintext) as mlk_<key_id>_<secret>."""
        key_id = secrets.token_hex(4)
        secret = secrets.token_urlsafe(24)
        obj = cls.objects.create(
            user=user,
            name=name,
            key_id=key_id,
            secret_hash=_hash(secret),
            scopes=list(scopes),
            expires_at=expires_at,
        )
        return obj, f"{KEY_PREFIX}{key_id}_{secret}"

    @classmethod
    def verify(cls, raw):
        """Return the active key matching the plaintext, or None."""
        parts = raw.split("_", 2)
        if len(parts) != 3 or parts[0] + "_" != KEY_PREFIX:  # noqa: PLR2004
            return None
        _, key_id, secret = parts
        obj = cls.objects.select_related("user").filter(key_id=key_id).first()
        if obj is None or not obj.is_active:
            return None
        if not hmac.compare_digest(obj.secret_hash, _hash(secret)):
            return None
        return obj

    @property
    def is_active(self):
        """Return True when the key is neither revoked nor expired."""
        return self.revoked_at is None and (
            self.expires_at is None or self.expires_at > timezone.now()
        )

    def touch(self):
        """Stamp last_used_at, writing at most once per TOUCH_INTERVAL."""
        now = timezone.now()
        updated = ApiKey.objects.filter(pk=self.pk).filter(
            Q(last_used_at__isnull=True) | Q(last_used_at__lt=now - TOUCH_INTERVAL)
        )
        if updated.update(last_used_at=now):
            self.last_used_at = now

    def as_dict(self):
        """Return the public fields. Never includes the secret or its hash."""

        def iso(value):
            return value.isoformat() if value else None

        return {
            "id": self.pk,
            "key_id": self.key_id,
            "name": self.name,
            "scopes": self.scopes,
            "created_at": iso(self.created_at),
            "last_used_at": iso(self.last_used_at),
            "expires_at": iso(self.expires_at),
            "revoked_at": iso(self.revoked_at),
        }


# ruff: noqa: DJ008
class AccessLog(models.Model):
    """Append-only record of what the ml command and MCP were asked to do."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.ForeignKey(ApiKey, on_delete=models.SET_NULL, null=True, blank=True)
    surface = models.CharField(max_length=8)
    action = models.CharField(max_length=40)
    ok = models.BooleanField()
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Newest first."""

        ordering = ["-created_at", "-id"]
