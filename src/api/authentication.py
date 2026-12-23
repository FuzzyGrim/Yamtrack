from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from apikeys.auth import credential, resolve

API_KEY_HEADER = "X-API-Key"


class ScopedTokenAuthentication(BaseAuthentication):
    """Accept API keys (mlk_...) and legacy user tokens on Token, Bearer or X-API-Key.

    Returns (user, Caller); the Caller carries the scopes granted to the request.
    """

    def authenticate(self, request):
        """Authenticate the request, or return None when it carries no credential."""
        caller = resolve(request)
        if caller is None:
            if credential(request) is None:
                return None
            msg = "Invalid token"
            raise AuthenticationFailed(msg)
        return (caller.user, caller)

    def authenticate_header(self, request):  # noqa: ARG002
        """Return the WWW-Authenticate header, so DRF responds with 401."""
        return "Bearer"
