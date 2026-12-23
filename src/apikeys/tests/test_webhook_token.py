from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apikeys.auth import resolve_key, webhook_user
from apikeys.models import ApiKey


class WebhookTokenTests(TestCase):
    """The token in a webhook URL opens the webhooks and nothing else."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )

    @override_settings(ML_LEGACY_TOKEN=False)
    def test_old_token_is_webhook_only(self):
        """Old token is webhook only."""
        self.assertIsNone(resolve_key(self.user.token))
        self.assertEqual(webhook_user(self.user.token), self.user)
        response = self.client.get(
            "/api/v1/media/", headers={"authorization": f"Bearer {self.user.token}"}
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(ML_LEGACY_TOKEN=True)
    def test_setting_brings_the_old_use_back(self):
        """Setting brings the old use back."""
        self.assertEqual(resolve_key(self.user.token).user, self.user)

    def test_scoped_webhook_key(self):
        """Scoped webhook key."""
        _key, ok = ApiKey.issue(self.user, "jellyfin", ["webhook:write"])
        _key, other = ApiKey.issue(self.user, "reader", ["library:read"])

        self.assertEqual(webhook_user(ok), self.user)
        self.assertIsNone(webhook_user(other))
        response = self.client.post(
            reverse("jellyfin_webhook", args=[other]),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)

    def test_a_bad_token_is_not_logged(self):
        """A bad token is not logged."""
        with self.assertLogs("integrations.views", "WARNING") as logs:
            self.client.post(reverse("plex_webhook", args=["sekretvalue"]))

        self.assertNotIn("sekretvalue", "".join(logs.output))
