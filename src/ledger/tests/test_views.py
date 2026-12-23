from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Kind, Work
from ledger import services
from ledger.models import Experience, Opinion
from ownership.models import Entitlement


class ViewTests(TestCase):
    """The pages render and the forms write."""

    def setUp(self):
        """Create a user, log in and make a movie."""
        self.user = get_user_model().objects.create_user(
            "u",
            password="p",  # noqa: S106
            rating_scale="5",
        )
        self.client.login(username="u", password="p")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.MOVIE, title="Heat")

    def test_pages_need_login(self):
        """Anonymous users are redirected to log in."""
        self.client.logout()
        for name in ("ml_library", "ml_data"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_ledger_sections_live_inside_settings(self):
        """Export, import, sync and tidy-up are sections of the Settings pages."""
        for name, text in (
            ("import_data", "Ledger import"),
            ("export_data", "Ledger export"),
            ("advanced", "Tidy Planning"),
        ):
            page = self.client.get(reverse(name))
            self.assertContains(page, text)
            self.assertContains(page, "Account")  # the settings sidebar is there
        library = self.client.get(reverse("ml_library"))
        self.assertContains(library, "Game library")  # the main sidebar, not settings
        self.assertNotContains(library, "Import Data")
        self.assertRedirects(
            self.client.get(reverse("ml_data")),
            reverse("import_data"),
            fetch_redirect_response=False,
        )
        self.client.post(
            reverse("ml_data"), {"action": "sync", "next": "https://evil.example/"}
        )

    def test_log_creates_experience_and_follows_rating(self):
        """Logging with a rating sets the standing rating; later logs follow it."""
        url = reverse("ml_log", args=[self.work.id])
        self.client.post(url, {"rating": "4", "review": "first"})
        self.client.post(url, {"rating": "4.5"})
        self.assertEqual(Experience.objects.count(), 2)
        standing = Opinion.objects.get(experience=None)
        self.assertEqual(standing.rating, Decimal("4.5"))

    def test_hand_set_rating_stops_following(self):
        """After a manual rating, later viewings do not change the overall rating."""
        self.client.post(reverse("ml_rate", args=[self.work.id]), {"rating": "5"})
        self.client.post(reverse("ml_log", args=[self.work.id]), {"rating": "2"})
        self.assertEqual(Opinion.objects.get(experience=None).rating, Decimal(5))

    def test_item_page_and_library_render(self):
        """Pages render with data and show the expected content."""
        services.log_experience(
            self.user, self.work, rating=Decimal("4.5"), review="Great"
        )
        Entitlement.objects.create(
            user=self.user,
            work=self.work,
            store="steam",
            kind="purchase",
            source="s",
            source_ref="1",
        )
        page = self.client.get(reverse("ml_work", args=[self.work.id]))
        self.assertContains(page, "Heat")
        self.assertContains(page, "Owned")
        library = self.client.get(reverse("ml_library") + "?filter=unplayed")
        self.assertNotContains(library, "Heat")  # played, so not in "never played"
        self.assertContains(self.client.get(reverse("ml_library")), "steam")

    def test_invalid_rating_is_ignored(self):
        """Out-of-range ratings are dropped, not stored."""
        self.assertIsNone(services.parse_rating("9"))
        self.assertIsNone(services.parse_rating("abc"))
        for bad in ("NaN", "sNaN", "Infinity", "-Infinity", "nan"):
            self.assertIsNone(services.parse_rating(bad))
        self.assertEqual(services.parse_rating("3.7"), Decimal("3.5"))

    def test_export_downloads(self):
        """Both exports respond with a download."""
        services.log_experience(self.user, self.work, rating=Decimal(4))
        jsonl = self.client.get(reverse("ml_export_jsonl"))
        self.assertEqual(jsonl.status_code, 200)
        self.assertIn("attachment", jsonl["Content-Disposition"])
        self.assertEqual(
            self.client.get(reverse("ml_export_markdown")).status_code, 200
        )
