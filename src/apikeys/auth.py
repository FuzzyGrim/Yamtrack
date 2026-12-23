"""Turn the credentials on a request into a Caller (user, scopes and key)."""

import hmac

from django.conf import settings

from apikeys.models import KEY_PREFIX, ApiKey
from apikeys.scopes import CALENDAR_SCOPE, LEGACY_SCOPES, Caller
from users.models import User

AUTH_SCHEMES = ("Token", "Bearer")
KEY_HEADER = "X-API-Key"


def credential(request):
    """Return the Token, Bearer or X-API-Key credential, or None."""
    parts = request.headers.get("Authorization", "").split()
    if len(parts) == 2 and parts[0] in AUTH_SCHEMES:  # noqa: PLR2004
        return parts[1]
    return request.headers.get(KEY_HEADER, "").strip() or None


def resolve(request):
    """Return the Caller for valid credentials on request, or None."""
    raw = credential(request)
    return resolve_key(raw) if raw else None


def resolve_key(raw):
    """Return the Caller for a raw credential string, or None."""
    if not raw:
        return None
    if raw.startswith(KEY_PREFIX):
        key = ApiKey.verify(raw)
        if key is None or CALENDAR_SCOPE in key.scopes:
            return None
        key.touch()
        return Caller(key.user, list(key.scopes), key)
    # The old User.token sits in webhook URLs, so it opens only the webhooks.
    # ML_LEGACY_TOKEN turns its old all-scope use back on while clients move.
    if not settings.ML_LEGACY_TOKEN:
        return None
    user = User.objects.filter(token=raw).first()
    if user is None or not hmac.compare_digest(user.token, raw):
        return None
    return Caller(user, list(LEGACY_SCOPES), None)


def webhook_user(raw):
    """Return the user a webhook URL belongs to, or None.

    Accepts a key with the webhook:write scope, or the older User.token.
    """
    if raw.startswith(KEY_PREFIX):
        key = ApiKey.verify(raw)
        if key is None or "webhook:write" not in key.scopes:
            return None
        key.touch()
        return key.user if key.user.is_active else None
    user = User.objects.filter(token=raw, is_active=True).first()
    if user is None or not hmac.compare_digest(user.token, raw):
        return None
    return user


def calendar_user(raw):
    """Return the owner of a calendar feed key, or None for anything else."""
    key = ApiKey.verify(raw)
    if key is None or key.scopes != [CALENDAR_SCOPE] or not key.user.is_active:
        return None
    key.touch()
    return key.user
