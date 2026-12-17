from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from api.middleware import ApiJsonErrorMiddleware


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
