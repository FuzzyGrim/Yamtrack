from importlib import reload

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import clear_url_caches

from config import urls


class SignupTests(TestCase):
    """Tests for the local sign-up page."""

    credentials = {
        "username": "newuser",
        "password1": "Str0ng-pass-123",
        "password2": "Str0ng-pass-123",
    }

    def reload_urls(self):
        """Build the URLs again with the current settings."""
        reload(urls)
        clear_url_caches()

    def test_signup_is_open_by_default(self):
        """Users can create a local account."""
        self.client.post("/accounts/signup/", self.credentials)

        self.assertTrue(get_user_model().objects.filter(username="newuser").exists())

    def test_signup_is_closed_when_only_social_accounts_are_allowed(self):
        """No local account can be created with SOCIALACCOUNT_ONLY."""
        self.addCleanup(self.reload_urls)

        with override_settings(SOCIALACCOUNT_ONLY=True):
            self.reload_urls()
            response = self.client.post("/accounts/signup/", self.credentials)
            login_page = self.client.get("/accounts/login/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(login_page.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="newuser").exists())
