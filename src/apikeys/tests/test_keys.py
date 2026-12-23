"""Key format, hashing, verification, REST, settings page, apikey command."""

import hashlib
import hmac
import json
import re
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from apikeys.models import ApiKey
from apikeys.scopes import DEFAULT_SCOPES
from users.models import User

KEY_RE = re.compile(r"^mlk_[0-9a-f]{8}_[A-Za-z0-9_-]{32}$")


class KeyModelTests(TestCase):
    """Issue, verify and touch keys."""

    def setUp(self):
        """Create a user with a key."""
        self.user = User.objects.create_user(username="ana", password="pw-test-123")  # noqa: S106

    def test_issue_format_and_no_plaintext_stored(self):
        """Test 1: the key has the mlk_ format and the secret is not stored."""
        obj, plain = ApiKey.issue(self.user, "laptop")
        self.assertRegex(plain, KEY_RE)
        secret = plain.split("_", 2)[2]
        self.assertNotEqual(obj.secret_hash, secret)
        self.assertEqual(obj.secret_hash, hashlib.sha256(secret.encode()).hexdigest())
        self.assertNotIn(secret, str(obj.__dict__))

    def test_verify_accepts_good_and_rejects_bad_keys(self):
        """Test 2: correct key ok; wrong, revoked and expired keys rejected."""
        obj, plain = ApiKey.issue(self.user, "a")
        self.assertEqual(ApiKey.verify(plain), obj)
        wrong = plain[:-1] + ("A" if plain[-1] != "A" else "B")
        self.assertIsNone(ApiKey.verify(wrong))
        obj.revoked_at = timezone.now()
        obj.save()
        self.assertIsNone(ApiKey.verify(plain))
        _, plain2 = ApiKey.issue(
            self.user, "b", expires_at=timezone.now() - timedelta(days=1)
        )
        self.assertIsNone(ApiKey.verify(plain2))

    def test_verify_uses_compare_digest(self):
        """Test 3: the secret hash is compared with hmac.compare_digest."""
        _, plain = ApiKey.issue(self.user, "c")
        with mock.patch(
            "apikeys.models.hmac.compare_digest", wraps=hmac.compare_digest
        ) as spy:
            ApiKey.verify(plain)
        spy.assert_called()

    def test_default_scopes(self):
        """Test 4: a new key gets listens:submit and listens:read."""
        obj, _ = ApiKey.issue(self.user, "d")
        self.assertEqual(obj.scopes, ["listens:submit", "listens:read"])
        self.assertEqual(list(DEFAULT_SCOPES), obj.scopes)

    def test_touch_writes_at_most_once_per_minute(self):
        """Test 8: last_used_at is written at most once per 60 seconds."""
        obj, _ = ApiKey.issue(self.user, "e")
        obj.touch()
        first = ApiKey.objects.get(pk=obj.pk).last_used_at
        self.assertIsNotNone(first)
        obj.touch()
        self.assertEqual(ApiKey.objects.get(pk=obj.pk).last_used_at, first)
        ApiKey.objects.filter(pk=obj.pk).update(
            last_used_at=timezone.now() - timedelta(seconds=61)
        )
        obj.touch()
        self.assertGreater(ApiKey.objects.get(pk=obj.pk).last_used_at, first)


class ScopeGrantTests(TestCase):
    """A key grants only its own scopes, and keys:manage only from a session."""

    def setUp(self):
        """Create a user and a client."""
        self.user = User.objects.create_user(username="ben", password="pw-test-123")  # noqa: S106
        self.client = Client()

    def _post(self, scopes, **headers):
        return self.client.post(
            "/apis/web/v1/user/apikeys",
            data=json.dumps({"name": "child", "scopes": scopes}),
            content_type="application/json",
            **headers,
        )

    def test_key_cannot_grant_scopes_it_lacks(self):
        """A listens:read key cannot create a library:read key."""
        _, plain = ApiKey.issue(self.user, "p", ["listens:read", "keys:manage"])
        resp = self._post(
            ["listens:read", "library:read"], HTTP_AUTHORIZATION=f"Token {plain}"
        )
        self.assertEqual(resp.status_code, 403)

    def test_key_cannot_grant_keys_manage_but_session_can(self):
        """Another key can not grant keys:manage; a session can."""
        _, plain = ApiKey.issue(self.user, "p", ["listens:read", "keys:manage"])
        resp = self._post(["keys:manage"], HTTP_AUTHORIZATION=f"Token {plain}")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["scope"], "keys:manage")
        ok = self._post(["listens:read"], HTTP_AUTHORIZATION=f"Token {plain}")
        self.assertEqual(ok.status_code, 201)
        self.client.force_login(self.user)
        self.assertEqual(self._post(["keys:manage"]).status_code, 201)


class CommandTests(TestCase):
    """The apikey management command."""

    def setUp(self):
        """Create a user to issue keys for."""
        User.objects.create_user(username="ben", password="pw-test-123")  # noqa: S106

    def run_cmd(self, *argv):
        """Run apikey with argv and return its stdout."""
        out = StringIO()
        call_command("apikey", *argv, stdout=out)
        return out.getvalue()

    def test_create_list_revoke_rotate_json(self):
        """Test 9: JSON envelopes; key shown on create and rotate only."""
        created = json.loads(
            self.run_cmd("create", "--user", "ben", "--name", "x", "--json")
        )
        self.assertTrue(created["ok"])
        self.assertEqual(created["command"], "apikey create")
        self.assertRegex(created["data"]["key"], KEY_RE)
        key_id = created["data"]["key_id"]

        listed = self.run_cmd("list", "--json")
        self.assertNotIn("mlk_", listed)
        self.assertIn(key_id, listed)

        revoked = json.loads(self.run_cmd("revoke", key_id, "--json"))
        self.assertIsNotNone(ApiKey.objects.get(key_id=key_id).revoked_at)
        self.assertEqual(revoked["command"], "apikey revoke")

        rotated = json.loads(self.run_cmd("rotate", key_id, "--json"))
        self.assertTrue(rotated["ok"])
        new = rotated["data"]["apikey"]["key_id"]
        self.assertNotEqual(new, key_id)
        self.assertEqual(ApiKey.objects.get(key_id=new).name, "x")
        self.assertIsNotNone(ApiKey.objects.get(key_id=key_id).revoked_at)


class ApiTests(TestCase):
    """The REST routes and the settings page."""

    def setUp(self):
        """Create a user, a manage key and a read-only key."""
        self.user = User.objects.create_user(username="cy", password="pw-test-123")  # noqa: S106
        self.client = Client()
        _, self.manage = ApiKey.issue(
            self.user, "mgr", ["keys:manage", "listens:submit"]
        )
        _, self.reader = ApiKey.issue(self.user, "rd", ["listens:read"])

    def auth(self, raw):
        """Return the header dict for a raw key."""
        return {"HTTP_AUTHORIZATION": f"Token {raw}"}

    def test_list_has_no_secrets_and_create_returns_key_once(self):
        """Test 10: list has no secrets; POST returns the key once; DELETE revokes."""
        listed = self.client.get("/apis/web/v1/user/apikeys", **self.auth(self.manage))
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn("mlk_", listed.content.decode())
        self.assertNotIn("secret_hash", listed.content.decode())

        made = self.client.post(
            "/apis/web/v1/user/apikeys",
            json.dumps({"name": "phone", "scopes": ["listens:submit"]}),
            content_type="application/json",
            **self.auth(self.manage),
        )
        self.assertEqual(made.status_code, 201)
        body = made.json()
        self.assertRegex(body["key"], KEY_RE)
        self.assertNotIn("secret_hash", body["apikey"])

        pk = body["apikey"]["id"]
        gone = self.client.delete(
            f"/apis/web/v1/user/apikeys/{pk}", **self.auth(self.manage)
        )
        self.assertEqual(gone.status_code, 204)
        self.assertIsNotNone(ApiKey.objects.get(pk=pk).revoked_at)

    def test_rest_needs_keys_manage_or_session(self):
        """Test 10 (cont): a read-only key gets 403; a session user passes."""
        denied = self.client.get("/apis/web/v1/user/apikeys", **self.auth(self.reader))
        self.assertEqual(denied.status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/apis/web/v1/user/apikeys").status_code, 200)

    def test_settings_page_renders_for_user_and_redirects_anonymous(self):
        """Test 11: settings page renders when logged in, 302 when anonymous."""
        anon = self.client.get("/settings/api-keys/")
        self.assertEqual(anon.status_code, 302)
        self.client.force_login(self.user)
        page = self.client.get("/settings/api-keys/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "API keys")
