"""Header forms, legacy tokens, scope errors on the listens routes."""

from django.test import Client, RequestFactory, TestCase

from apikeys.auth import resolve
from apikeys.models import ApiKey
from users.models import User


class AuthTests(TestCase):
    """Credential parsing and scope enforcement."""

    def setUp(self):
        """Create a user with a submit-and-read key and a legacy token."""
        self.user = User.objects.create_user(username="dee", password="pw-test-123")  # noqa: S106
        _, self.raw = ApiKey.issue(self.user, "k", ["listens:submit", "listens:read"])
        self.factory = RequestFactory()

    def test_three_header_forms_and_unknown_scheme(self):
        """Test 5: Token, Bearer and X-API-Key work; an unknown scheme does not."""
        for headers in (
            {"HTTP_AUTHORIZATION": f"Token {self.raw}"},
            {"HTTP_AUTHORIZATION": f"Bearer {self.raw}"},
            {"HTTP_X_API_KEY": self.raw},
        ):
            with self.subTest(headers=headers):
                caller = resolve(self.factory.get("/", **headers))
                self.assertEqual(caller.user, self.user)
        self.assertIsNone(
            resolve(self.factory.get("/", HTTP_AUTHORIZATION=f"Basic {self.raw}"))
        )

    def test_legacy_token_scopes(self):
        """Test 6: legacy User.token gets every scope except keys:manage."""
        caller = resolve(
            self.factory.get("/", HTTP_AUTHORIZATION=f"Token {self.user.token}")
        )
        self.assertIn("listens:submit", caller.scopes)
        self.assertIn("listens:read", caller.scopes)
        self.assertNotIn("keys:manage", caller.scopes)

    def test_missing_scope_is_403_naming_scope(self):
        """Test 7: a key without listens:read gets 403 naming the scope."""
        _, weak = ApiKey.issue(self.user, "w", ["listens:submit"])
        response = Client().get(
            "/apis/web/v1/user/apikeys",
            HTTP_AUTHORIZATION=f"Token {weak}",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["scope"], "keys:manage")
        self.assertEqual(response.json()["error"], "missing scope")

    def test_listens_submit_scope_enforced(self):
        """Test 7 (listens): a read-only key cannot submit listens."""
        _, reader = ApiKey.issue(self.user, "r", ["listens:read"])
        response = Client().post(
            "/1/submit-listens",
            data="{}",
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Token {reader}",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["scope"], "listens:submit")
