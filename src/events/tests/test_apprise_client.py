import json
import socket
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from config import mock_http
from events import apprise_client

DISCORD_URL = f"discord://{'1' * 18}/{'a' * 68}"


class Handler(BaseHTTPRequestHandler):
    """Record the requests, and redirect the ones to /redirect."""

    def do_POST(self):
        """Handle the notifications."""
        self.server.requests.append(self.path)
        if self.path.startswith("/redirect"):
            self.send_response(307)
            self.send_header("Location", "http://127.0.0.2:1/")
        else:
            self.send_response(200)
        self.end_headers()

    def log_message(self, *_args):
        """Don't log the requests."""


class LocalServerMixin:
    """Run a server in the loopback address, standing for an internal service."""

    def setUp(self):
        """Start the server."""
        super().setUp()
        real_send = patch("requests.Session.send", mock_http.real_send)
        real_send.start()
        self.addCleanup(real_send.stop)
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests = []
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)


class NotifyTests(LocalServerMixin, SimpleTestCase):
    """Test the destinations of the notifications."""

    def notify(self, *urls):
        """Send a notification to the URLs."""
        return apprise_client.notify(list(urls), "Title", "Body")

    def test_private_hosts_are_blocked(self):
        """Test that private hosts are never connected to."""
        for host in ("127.0.0.1", "localhost"):
            with self.subTest(host=host):
                sent, blocked = self.notify(f"json://{host}:{self.port}/")
                self.assertFalse(sent)
                self.assertTrue(blocked)

        self.assertEqual(self.server.requests, [])

    def test_all_urls_are_guarded(self):
        """Test that sending to several URLs doesn't skip the guard."""
        sent, blocked = self.notify(
            f"json://127.0.0.1:{self.port}/1",
            f"json://127.0.0.1:{self.port}/2",
        )

        self.assertFalse(sent)
        self.assertEqual(blocked, ["127.0.0.1", "127.0.0.1"])
        self.assertEqual(self.server.requests, [])

    def test_email_is_guarded(self):
        """Test that services that don't use HTTP are guarded too."""
        sent, blocked = self.notify(
            f"mailto://user:pass@example.com?smtp=127.0.0.1&port={self.port}"
            "&mode=insecure",
        )

        self.assertFalse(sent)
        self.assertEqual(blocked, ["127.0.0.1"])

    def test_hosts_allowed_by_the_admin(self):
        """Test that private hosts can be allowed by address, network or name."""
        for host in ("127.0.0.1", "127.0.0.0/24", "localhost"):
            with (
                self.subTest(host=host),
                override_settings(NOTIFICATION_ALLOWED_HOSTS=[host]),
            ):
                self.server.requests.clear()
                sent, blocked = self.notify(f"json://127.0.0.1:{self.port}/")
                self.assertTrue(sent)
                self.assertEqual(blocked, [])
                self.assertEqual(len(self.server.requests), 1)

    @override_settings(NOTIFICATION_ALLOWED_HOSTS=["127.0.0.1"])
    def test_redirect_to_private_host_is_blocked(self):
        """Test that an allowed host can't redirect to one that isn't."""
        sent, blocked = self.notify(f"json://127.0.0.1:{self.port}/redirect")

        self.assertEqual(self.server.requests, ["/redirect"])
        self.assertFalse(sent)
        self.assertEqual(blocked, ["127.0.0.2"])

    @override_settings(NOTIFICATION_ALLOWED_HOSTS=["127.0.0.1"])
    def test_url_saved_before_the_validation_is_skipped(self):
        """Test that an unsafe URL already saved isn't used."""
        sent, _ = self.notify(f"json://127.0.0.1:{self.port}/?+SET%20key=value")

        self.assertFalse(sent)
        self.assertEqual(self.server.requests, [])

    def test_other_connections_are_not_guarded(self):
        """Test that only the notifications are guarded."""
        self.notify(f"json://127.0.0.1:{self.port}/")

        with socket.create_connection(("127.0.0.1", self.port)):
            pass


class ConnectionGuardTests(SimpleTestCase):
    """Test the addresses allowed by the guard."""

    def test_allows(self):
        """Test that only public addresses are allowed."""
        guard = apprise_client.ConnectionGuard(allowed_networks=[])

        for host in ("1.1.1.1", "2606:4700:4700::1111"):
            with self.subTest(host=host):
                self.assertTrue(guard.allows(host))

        for host in (
            "10.0.0.1",
            "172.17.0.2",
            "192.168.1.1",
            "169.254.169.254",
            "0.0.0.0",  # noqa: S104
            "224.0.0.1",
            "::1",
            "::ffff:127.0.0.1",
            "fe80::1%eth0",
            "fd00::1",
            "redis",
            "/var/run/docker.sock",
        ):
            with self.subTest(host=host):
                self.assertFalse(guard.allows(host))


class IsValidUrlTests(SimpleTestCase):
    """Test the validation of the notification URLs."""

    def test_valid_urls(self):
        """Test that common URLs are valid."""
        for url in (
            DISCORD_URL,
            "ntfy://ntfy.example.com/topic",
            "json://example.com/?+X-Token=value&method=PUT",
        ):
            with self.subTest(url=url):
                self.assertTrue(apprise_client.is_valid_url(url))

    def test_invalid_header_names(self):
        """Test that header names can't be used to inject commands."""
        for service in ("json", "xml", "form"):
            for name in ("SET%20key", "SET%2520key", "A%0D%0AB"):
                with self.subTest(service=service, name=name):
                    self.assertFalse(
                        apprise_client.is_valid_url(
                            f"{service}://example.com/?+{name}=value",
                        ),
                    )

    def test_invalid_header_names_of_template(self):
        """Test that the request made to get a template is checked too."""
        template = "http%3A%2F%2Fexample.com%2Ft.json%3F%2BSET%2520key%3Dvalue"

        self.assertFalse(
            apprise_client.is_valid_url(f"{DISCORD_URL}?template={template}"),
        )

    def test_local_files(self):
        """Test that the files of the server can't be sent as a template."""
        with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
            json.dump({"content": "secret"}, file)
            file.flush()
            url = f"{DISCORD_URL}?template={file.name}"

            self.assertFalse(apprise_client.is_valid_url(url))
            with patch("requests.post") as mock_post:
                sent, _ = apprise_client.notify([url], "Title", "Body")

        self.assertFalse(sent)
        mock_post.assert_not_called()


class NotificationViewTests(LocalServerMixin, TestCase):
    """Test the notification settings with URLs of private hosts."""

    def setUp(self):
        """Log in."""
        super().setUp()
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

    def test_test_notification_reports_blocked_host(self):
        """Test that the user is told that the host isn't allowed."""
        self.user.notification_urls = f"json://127.0.0.1:{self.port}/"
        self.user.save()

        response = self.client.get(reverse("test_notification"))

        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(len(messages), 1)
        self.assertIn("can't be sent to 127.0.0.1", messages[0])
        self.assertEqual(self.server.requests, [])

    def test_form_rejects_injected_header(self):
        """Test that a URL with a command as a header isn't saved."""
        self.client.post(
            reverse("notifications"),
            {"notification_urls": "json://redis:6379/?method=GET&+SET%20key=value"},
        )

        self.user.refresh_from_db()
        self.assertEqual(self.user.notification_urls, "")
