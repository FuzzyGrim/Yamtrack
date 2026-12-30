import logging
from http import HTTPStatus as HTTP  # noqa: N814

from django.conf import settings
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback

from app.providers.services import ProviderAPIError

logger = logging.getLogger(__name__)

SERVER_ERROR_DETAIL = "Internal server error."


class ApiError(APIException):
    """Stop handling a request and return `{"detail": detail}` with a status.

    `exc` is the exception that caused the error: its message is returned under
    `debug` when DEBUG is enabled. `headers` are added to the response.
    """

    def __init__(self, detail, status, *, exc=None, headers=None):  # noqa: D107
        super().__init__(detail)
        self.status_code = status
        self.exc = exc
        self.headers = headers or {}


def api_exception_handler(exc, context):
    """Return API errors as `{"detail": str}`, plus `errors` for validation errors.

    Provider failures are returned with the provider error message, as a 404 when
    the provider doesn't have the requested media and as a 502 otherwise.
    Unhandled exceptions are logged and returned as a 500, with the exception
    message under `debug` when DEBUG is enabled.
    """
    if isinstance(exc, ProviderAPIError):
        exc = _provider_error(exc)

    response = exception_handler(exc, context)
    if response is None:
        return _server_error_response(exc, context)

    if isinstance(exc, ApiError):
        for name, value in exc.headers.items():
            response[name] = value
        if exc.exc is not None and settings.DEBUG:
            response.data["debug"] = str(exc.exc)
        return response

    if not isinstance(exc, ValidationError):
        return response

    errors = response.data
    if not isinstance(errors, dict):
        errors = {"non_field_errors": errors}

    response.data = {
        "detail": f"Invalid request: {', '.join(errors)}.",
        "errors": errors,
    }
    return response


def _provider_error(exc):
    """Return the API error of a provider failure, which the provider logged."""
    if exc.status_code == HTTP.NOT_FOUND:
        return ApiError(str(exc), HTTP.NOT_FOUND)
    return ApiError(str(exc), HTTP.BAD_GATEWAY)


def _server_error_response(exc, context):
    """Log an unhandled exception and build its 500 response."""
    request = context.get("request")
    logger.error(
        "Unhandled exception during API request: %s",
        getattr(request, "path", ""),
        exc_info=exc,
    )
    set_rollback()
    return Response(server_error_data(exc), status=HTTP.INTERNAL_SERVER_ERROR)


def server_error_data(exc):
    """Return the body of the 500 response of an unhandled exception.

    The exception message is only added in debug mode, under `debug`.
    """
    data = {"detail": SERVER_ERROR_DETAIL}
    if settings.DEBUG:
        data["debug"] = str(exc)
    return data
