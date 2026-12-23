"""API key scopes, the caller record and the decorator that enforces scopes."""

from functools import wraps
from typing import NamedTuple

from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware

SCOPES = (
    "listens:submit",
    "listens:read",
    "library:read",
    "library:write",
    "profile:read",
    "keys:manage",
    "webhook:write",
)
DEFAULT_SCOPES = ("listens:submit", "listens:read")
# Legacy User.token grants everything except managing keys.
LEGACY_SCOPES = tuple(scope for scope in SCOPES if scope != "keys:manage")
# Opens the two calendar feeds and nothing else. Kept out of SCOPES so it cannot be
# mixed with other scopes or granted through the API or command.
CALENDAR_SCOPE = "calendar:read"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


class Caller(NamedTuple):
    """The caller: user, granted scopes, and the ApiKey (None for session or legacy)."""

    user: object
    scopes: list
    key: object


def requires_scope(scope):
    """Return a decorator letting through only requests whose credentials grant scope.

    A logged-in session passes any scope; unsafe methods then must carry a CSRF token.
    Missing credentials give 401, a missing scope gives 403 naming the scope.
    """

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            from apikeys.auth import resolve  # noqa: PLC0415 (auth imports this module)

            caller = resolve(request)
            if caller is None:
                if not request.user.is_authenticated:
                    return JsonResponse(
                        {"error": "authentication required"}, status=401
                    )
                if request.method not in SAFE_METHODS:
                    rejected = CsrfViewMiddleware(lambda _req: None).process_view(
                        request, lambda _req: None, args, kwargs
                    )
                    if rejected is not None:
                        return rejected
                caller = Caller(request.user, list(SCOPES), None)
            elif scope not in caller.scopes:
                return JsonResponse(
                    {"error": "missing scope", "scope": scope}, status=403
                )
            request.api_caller = caller
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
