from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from api.middleware import ApiEnabledMiddleware, ApiJsonErrorMiddleware


class ApiJsonErrorMiddlewareTests(SimpleTestCase):
    """Test the JSON errors of the requests that DRF doesn't handle."""

    def setUp(self):
        """Create the middleware of an HTML error response."""
        self.factory = RequestFactory()
        self.middleware = ApiJsonErrorMiddleware(
            lambda _request: HttpResponse("<h1>Not Found</h1>", status=404),
        )

    def test_html_errors_are_converted_to_json(self):
        """HTML errors of API paths should only have the status phrase."""
        for debug in (False, True):
            with self.subTest(debug=debug), override_settings(DEBUG=debug):
                response = self.middleware(self.factory.get("/api/v1/unknown/"))

                self.assertEqual(response.status_code, 404)
                self.assertJSONEqual(response.content, {"detail": "Not Found"})

    def test_html_errors_of_other_paths_are_kept(self):
        """Errors outside of the API should stay as they are."""
        response = self.middleware(self.factory.get("/unknown/"))

        self.assertEqual(response.content, b"<h1>Not Found</h1>")

    def test_exceptions_use_the_api_error_format(self):
        """Unhandled exceptions should return the 500 of the API views."""
        request = self.factory.get("/api/v1/media/")
        exception = RuntimeError("boom")

        with self.assertLogs("api.middleware", level="ERROR"):
            response = self.middleware.process_exception(request, exception)
        self.assertEqual(response.status_code, 500)
        self.assertJSONEqual(response.content, {"detail": "Internal server error."})

        with (
            override_settings(DEBUG=True),
            self.assertLogs("api.middleware", level="ERROR"),
        ):
            response = self.middleware.process_exception(request, exception)
        self.assertJSONEqual(
            response.content,
            {"detail": "Internal server error.", "debug": "boom"},
        )

    @override_settings(FORCE_SCRIPT_NAME="/yamtrack")
    def test_html_errors_are_converted_under_a_subpath(self):
        """HTML errors should become JSON when hosted under a subpath."""
        middleware = ApiJsonErrorMiddleware(
            lambda _request: HttpResponse("<h1>Not Found</h1>", status=404),
        )

        response = middleware(RequestFactory().get("/api/v1/unknown/"))

        self.assertEqual(response.status_code, 404)
        self.assertJSONEqual(response.content, {"detail": "Not Found"})


class ApiEnabledMiddlewareTests(SimpleTestCase):
    """Test the API_ENABLED setting."""

    def setUp(self):
        """Create the middleware of a successful response."""
        self.factory = RequestFactory()
        self.middleware = ApiEnabledMiddleware(
            lambda _request: HttpResponse("ok"),
        )

    @override_settings(API_ENABLED=False)
    def test_api_paths_are_not_found_when_disabled(self):
        """API paths should return 404 when the API is disabled."""
        for path in ("/api/v1/info/", "/api/v1/media/", "/api/v1/docs/"):
            with self.subTest(path=path):
                response = self.middleware(self.factory.get(path))

                self.assertEqual(response.status_code, 404)
                self.assertJSONEqual(
                    response.content,
                    {"detail": "The API is disabled."},
                )

    @override_settings(API_ENABLED=False, FORCE_SCRIPT_NAME="/yamtrack")
    def test_api_paths_are_not_found_under_a_subpath(self):
        """API paths should return 404 when hosted under a subpath."""
        response = self.middleware(self.factory.get("/api/v1/info/"))

        self.assertEqual(response.status_code, 404)
        self.assertJSONEqual(response.content, {"detail": "The API is disabled."})

    @override_settings(API_ENABLED=False)
    def test_other_paths_are_kept_when_disabled(self):
        """Paths outside of the API should work when the API is disabled."""
        response = self.middleware(self.factory.get("/home"))

        self.assertEqual(response.content, b"ok")

    @override_settings(API_ENABLED=True)
    def test_api_paths_are_kept_when_enabled(self):
        """API paths should reach the views when the API is enabled."""
        response = self.middleware(self.factory.get("/api/v1/info/"))

        self.assertEqual(response.content, b"ok")
