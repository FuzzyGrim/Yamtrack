import logging
from http import HTTPStatus as HTTP  # noqa: N814

from django.conf import settings
from django.http import JsonResponse
from django.template.response import ContentNotRenderedError, TemplateResponse

from api.exceptions import server_error_data

logger = logging.getLogger(__name__)


class ApiEnabledMiddleware:
    """Return 404 for every API path when the API_ENABLED setting is off."""

    def __init__(self, get_response):  # noqa: D107
        self.get_response = get_response

    def __call__(self, request):  # noqa: D102
        if not settings.API_ENABLED and request.path_info.startswith("/api/"):
            return JsonResponse(
                {"detail": "The API is disabled."},
                status=HTTP.NOT_FOUND,
            )
        return self.get_response(request)


class ApiJsonErrorMiddleware:
    """Convert HTML error responses for API paths into JSON responses."""

    def __init__(self, get_response):  # noqa: D107
        self.get_response = get_response

    def __call__(self, request):  # noqa: D102
        response = self.get_response(request)
        path = self._get_request_path(request)

        if path.startswith("/api/") and response is not None:
            response = self._handle_template_response(response, path)
            status = getattr(response, "status_code", HTTP.OK)
            content_type = self._get_content_type(response)

            if self._should_convert_to_json(status, content_type):
                return self._build_json_error_response(status)

        return response

    def _get_request_path(self, request):
        """Safely extract the request path, without the BASE_URL prefix."""
        try:
            return request.path_info or ""
        except Exception:  # noqa: BLE001
            return ""

    def _handle_template_response(self, response, path):
        """Render TemplateResponse if needed."""
        if isinstance(response, TemplateResponse):
            try:
                response = response.render()
            except ContentNotRenderedError:
                logger.exception(
                    "TemplateResponse could not be rendered for %s",
                    path,
                )
            except Exception:
                logger.exception(
                    "Error while rendering TemplateResponse for %s",
                    path,
                )
        return response

    def _get_content_type(self, response):
        """Extract content type from response."""
        if hasattr(response, "headers"):
            return response.headers.get("Content-Type", "")

        if hasattr(response, "get"):
            try:
                return response.get("Content-Type", "")
            except Exception:  # noqa: BLE001
                return getattr(response, "content_type", "")

        return getattr(response, "content_type", "")

    def _should_convert_to_json(self, status, content_type):
        """Determine if response should be converted to JSON."""
        if content_type and "application/json" in content_type:
            return False
        return status >= HTTP.BAD_REQUEST and (
            not content_type or "html" in content_type.lower()
        )

    @staticmethod
    def _build_json_error_response(status):
        """Build the JSON error response of an HTML error response."""
        try:
            detail = HTTP(status).phrase
        except ValueError:
            detail = "Unknown status"
        return JsonResponse({"detail": detail}, status=status)

    def process_exception(self, request, exception):
        """Intercept unhandled exceptions for API paths and return JSON.

        This prevents Django from rendering the HTML technical 500 page
        (when DEBUG=True) for API calls.
        """
        path = self._get_request_path(request)

        if not path.startswith("/api/"):
            return None

        logger.error(
            "Unhandled exception during API request: %s",
            path,
            exc_info=exception,
        )

        return JsonResponse(
            server_error_data(exception),
            status=HTTP.INTERNAL_SERVER_ERROR,
        )
