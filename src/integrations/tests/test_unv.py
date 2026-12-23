import json
import logging
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from integrations import unv

ENTRIES = [
    {"provider": "Tmdb", "api_key": "tmdb-value"},
    {"provider": "Tmdb", "api_key": "from-bundle", "secretType": "bundle"},
    {
        "provider": "Twitch",
        "api_secret": "twitch-secret",
        "extra_vars": [{"key": "client_id", "value": "twitch-id"}],
    },
    {"provider": "Unlisted", "api_key": "never-taken"},
]


class FakeVault(BaseHTTPRequestHandler):
    """Answer the two routes the client uses."""

    def do_POST(self):
        """Sign in."""
        length = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(length))
        self.server.sign_ins.append(body)
        self._send(self.server.auth_status, {"token": "session"})

    def do_GET(self):
        """Read entries."""
        self.server.reads.append(self.path)
        statuses = self.server.statuses
        status = statuses.pop(0) if statuses else 200
        self._send(status, {"entries": ENTRIES})

    def _send(self, status, body):
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Retry-After", "900")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        """Stay quiet."""


class UnvSourceTests(SimpleTestCase):
    """The vault client against a fake server."""

    def setUp(self):
        """Start a fake server and point the client at it."""
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeVault)
        self.server.sign_ins, self.server.reads, self.server.statuses = [], [], []
        self.server.auth_status = 200
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        token = Path(folder.name, "token")
        token.write_text("vault-token\n", encoding="utf-8")
        env = patch.dict(
            "os.environ",
            {
                "UNV_URL": f"http://127.0.0.1:{self.server.server_port}",
                "UNV_TOKEN_FILE": str(token),
                "UNV_PROJECT": "medialedger",
                "UNV_ENTRIES": "TMDB_API=Tmdb, IGDB_ID=Twitch:client_id,"
                " IGDB_SECRET=Twitch:api_secret",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.source = unv.UnvSource()

    def test_takes_listed_fields_and_caches(self):
        """Only mapped values come back, from one sign-in and one read."""
        expected = {
            "TMDB_API": "tmdb-value",
            "IGDB_ID": "twitch-id",
            "IGDB_SECRET": "twitch-secret",
        }
        self.assertEqual(self.source.values(), expected)
        self.assertEqual(self.source.values(), expected)
        self.assertEqual(self.server.sign_ins, [{"token": "vault-token"}])
        self.assertEqual(len(self.server.reads), 1)
        self.assertIn("project=medialedger", self.server.reads[0])
        self.assertIn("providers=Tmdb%2CTwitch", self.server.reads[0])

    def test_signs_in_again_once_on_401(self):
        """An expired session is renewed; a second 401 gives up."""
        self.server.statuses = [401]
        self.assertIn("TMDB_API", self.source.values())
        self.assertEqual(len(self.server.sign_ins), 2)

        self.server.statuses = [401, 401]
        self.source._next = 0
        with self.assertLogs(unv.logger, logging.WARNING):
            self.assertEqual(self.source.values(), {})
        self.assertEqual(len(self.server.sign_ins), 3)

    def test_failures_back_off_without_leaking(self):
        """Rate limit, lock and outage give nothing and are not retried at once."""
        for status, wait in ((429, 900), (503, unv.RETRY)):
            self.server.auth_status = status
            source = unv.UnvSource()
            with self.assertLogs(unv.logger, logging.WARNING) as logs:
                self.assertEqual(source.values(), {})
            self.assertNotIn("vault-token", "".join(logs.output))
            self.assertAlmostEqual(source._next - unv.time.monotonic(), wait, delta=5)
            calls = len(self.server.sign_ins)
            source.values()
            self.assertEqual(len(self.server.sign_ins), calls)

        with (
            patch.dict("os.environ", {"UNV_URL": "http://127.0.0.1:1"}),
            self.assertLogs(unv.logger, logging.WARNING),
        ):
            self.assertEqual(self.source.values(), {})

    def test_plain_http_only_on_private_networks(self):
        """Allow https anywhere; http for loopback, private and container names."""
        for url in (
            "https://vault.example.com",
            "http://localhost:8743",
            "http://192.168.1.5",
            "http://unv:8743",
        ):
            self.assertTrue(unv.is_safe_url(url), url)
        for url in ("http://vault.example.com", "http://8.8.8.8", "ftp://unv"):
            self.assertFalse(unv.is_safe_url(url), url)
        with patch.dict("os.environ", {"UNV_ALLOW_HTTP": "1"}):
            self.assertTrue(unv.is_safe_url("http://vault.example.com"))
