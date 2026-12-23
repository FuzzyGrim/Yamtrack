"""Login, logout, anonymous endpoints, and the 401 and 403 rules."""

import json

from django.test import Client

from webapi.tests.support import BASE, PASSWORD, WebApiCase, bearer

READS = (
    ("listens", "listens:read"),
    ("now-playing", "listens:read"),
    ("top/tracks", "listens:read"),
    ("top/albums", "listens:read"),
    ("top/artists", "listens:read"),
    ("stats", "listens:read"),
    ("summary", "listens:read"),
    ("first-activity", "listens:read"),
    ("listen-activity", "listens:read"),
    ("search?q=a", "library:read"),
)


class AuthTests(WebApiCase):
    """Session login and the scope rules shared by every read endpoint."""

    def _login(self, username, password):
        return self.client.post(
            BASE + "login",
            json.dumps({"username": username, "password": password}),
            content_type="application/json",
        )

    def test_login_ok_sets_session(self):
        """Good credentials give 200 with the username and a session cookie."""
        response = self._login("ana", PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"user": {"username": "ana"}})
        self.assertIn("sessionid", response.cookies)

    def test_login_bad_password_401(self):
        """A wrong password gives 401 JSON and no session."""
        response = self._login("ana", "wrong")
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.json())
        self.assertNotIn("sessionid", response.cookies)

    def test_logout_ends_session(self):
        """Logout gives 204 and the session no longer passes."""
        self._login("ana", PASSWORD)
        self.assertEqual(self.client.get(BASE + "listens").status_code, 200)
        self.assertEqual(self.client.post(BASE + "logout").status_code, 204)
        self.assertEqual(self.client.get(BASE + "listens").status_code, 401)

    def test_config_and_health_are_anonymous(self):
        """Config and health answer without credentials."""
        self.assertEqual(
            Client().get(BASE + "config").json(), {"default_theme": "dark"}
        )
        self.assertEqual(Client().get(BASE + "health").json(), {"status": "ok"})

    def test_every_read_endpoint_401_anonymous(self):
        """No credentials gives 401 on every read endpoint."""
        for path, _scope in READS:
            with self.subTest(path=path):
                response = Client().get(BASE + path)
                self.assertEqual(response.status_code, 401)

    def test_every_read_endpoint_403_wrong_scope(self):
        """A key without the needed scope gives 403 naming that scope."""
        for path, scope in READS:
            with self.subTest(path=path):
                other = (
                    "listens:submit" if scope != "listens:submit" else "profile:read"
                )
                response = Client().get(BASE + path, **bearer(self.ana, [other]))
                self.assertEqual(response.status_code, 403)
                self.assertEqual(
                    response.json(), {"error": "missing scope", "scope": scope}
                )

    def test_session_passes_any_scope(self):
        """A logged-in session reads without an API key."""
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(BASE + "stats").status_code, 200)
