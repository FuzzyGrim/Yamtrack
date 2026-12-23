from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from config import jobs
from integrations import provider_keys
from integrations.models import ProviderKey


class ProviderKeyTests(TestCase):
    """The provider key panel and its precedence."""

    def setUp(self):
        """Log in as an admin and leave settings as they were afterwards."""
        admin = get_user_model().objects.create_superuser("boss")
        self.client.force_login(admin)
        self.url = reverse("provider_keys")
        self.addCleanup(self._restore)

    def _restore(self):
        ProviderKey.objects.all().delete()
        provider_keys.apply()

    def test_save_encrypts_applies_and_never_echoes(self):
        """A saved key is encrypted, live, and absent from the page."""
        before = settings.COMICVINE_API
        self.client.post(self.url, {"name": "COMICVINE_API", "value": "s3cret-abc"})
        self.assertNotIn("s3cret", ProviderKey.objects.get().value)
        self.assertEqual(settings.COMICVINE_API, "s3cret-abc")
        response = self.client.get(self.url)
        self.assertContains(response, "Set (panel)")
        self.assertNotContains(response, "s3cret")

        self.client.post(self.url, {"name": "COMICVINE_API", "remove": "1"})
        self.assertEqual(settings.COMICVINE_API, before)

    def test_environment_wins(self):
        """An environment value locks the row and ignores the panel."""
        before = settings.COMICVINE_API
        provider_keys.save("COMICVINE_API", "from-panel")
        with patch.dict("os.environ", {"COMICVINE_API": "from-env"}):
            provider_keys.apply()
            self.assertEqual(settings.COMICVINE_API, before)
            self.assertContains(self.client.get(self.url), "Set (environment)")

    def test_hardcover_gets_bearer_prefix(self):
        """Hardcover keys are stored in the form the provider needs."""
        provider_keys.save("HARDCOVER_API", "abc")
        provider_keys.apply()
        self.assertEqual(settings.HARDCOVER_API, "Bearer abc")

    def test_non_admin_is_refused(self):
        """Other users get 403 and see no link."""
        user = get_user_model().objects.create_user("someone")
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        response = self.client.post(self.url, {"name": "TMDB_API", "value": "x"})
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(self.client.get(reverse("integrations")), self.url)

    def test_admin_sees_link(self):
        """The panel is reachable from Integrations."""
        self.assertContains(self.client.get(reverse("integrations")), self.url)

    def test_key_switches_optional_job_on(self):
        """A panel key schedules its job without a restart."""
        with self.settings(LASTFM_USER="someone", LASTFM_API_KEY=""):
            self.assertNotIn("sync_lastfm", jobs._optional_schedule())
            provider_keys.save("LASTFM_API_KEY", "k")
            self.assertIn("sync_lastfm", jobs._refresh_keys(set()))
            provider_keys.remove("LASTFM_API_KEY")
            self.assertEqual(jobs._refresh_keys({"sync_lastfm"}), set())
