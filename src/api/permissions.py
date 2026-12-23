"""API key scope check for the REST API.

Kept apart from api.scopes: DRF imports this while rest_framework.views loads.
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from apikeys.scopes import Caller


class HasScope(BasePermission):
    """Require the view's read_scope or write_scope from the caller's API key."""

    def has_permission(self, request, view):
        """Return whether the key grants the scope; other credentials pass."""
        if not isinstance(request.auth, Caller):
            return True
        name = "read_scope" if request.method in SAFE_METHODS else "write_scope"
        scope = getattr(view, name, None)
        if scope in request.auth.scopes:
            return True
        self.message = f"Missing scope: {scope}"
        return False
