"""Optional API-key scopes and an audit log for the ml command and MCP.

Both run as local processes. With no key they act as the user named on the command
line; with a key they are limited to its scopes. Every call is logged either way.
"""

from apikeys.models import AccessLog, ApiKey
from apikeys.scopes import CALENDAR_SCOPE

READ = "library:read"
WRITE = "library:write"
TOKEN_ENV = "ML_TOKEN"  # noqa: S105 (the variable name, not a token)


class AccessError(Exception):
    """The token is unusable or lacks the scope."""


def resolve(user, token):
    """Return the key for token, or None without one. Raise if it is not this user's."""
    if not token:
        return None
    key = ApiKey.verify(token)
    if key is None or key.user_id != user.id or CALENDAR_SCOPE in key.scopes:
        msg = "Token is invalid, expired, revoked or belongs to another user"
        raise AccessError(msg)
    return key


def check(key, scope):
    """Raise unless there is no key, or the key is still active and grants scope."""
    if key is None:
        return
    key.refresh_from_db()
    if not key.is_active or scope not in key.scopes:
        msg = f"Token lacks scope {scope}"
        raise AccessError(msg)


def record(user, key, surface, action, *, ok, detail=""):
    """Append one audit row."""
    AccessLog.objects.create(
        user=user,
        key=key,
        surface=surface,
        action=action[:40],
        ok=ok,
        detail=detail[:500],
    )
