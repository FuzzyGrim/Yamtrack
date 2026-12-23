from django.contrib.auth import get_user_model
from django.test import TestCase


class PublicWebTests(TestCase):
    """Crawlers, monitors and browsers get what they expect."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.user.profile_private = False
        self.user.save(update_fields=["profile_private"])

    def test_head_is_allowed(self):
        """Head is allowed."""
        self.assertEqual(self.client.head("/u/u/").status_code, 200)

    def test_robots_and_sitemap(self):
        """Robots and sitemap."""
        self.assertContains(self.client.get("/robots.txt"), "Sitemap: ")
        self.assertContains(self.client.get("/sitemap.xml"), "/u/u/journal")

    def test_private_profiles_stay_out_of_the_sitemap(self):
        """Private profiles stay out of the sitemap."""
        self.user.profile_private = True
        self.user.save(update_fields=["profile_private"])

        self.assertNotContains(self.client.get("/sitemap.xml"), "/u/u/")

    def test_headers_once_and_cookies_secure_on_https(self):
        """Headers once and cookies secure on https."""
        response = self.client.get("/accounts/login/", secure=True)

        self.assertIn("frame-ancestors", response["Content-Security-Policy"])
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.assertTrue(response.cookies["csrftoken"]["secure"])
