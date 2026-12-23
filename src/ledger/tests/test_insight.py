"""Rewind, taste profile, achievements table and the catch-up digest."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Kind, Work
from gameplay.models import Achievement
from ledger import insight
from ledger.models import Experience, Opinion, Progress
from relations.models import Franchise, FranchiseMembership


class InsightTests(TestCase):
    """One film logged and rated this year."""

    def setUp(self):
        """Create a logged, rated film and log in."""
        self.user = get_user_model().objects.create_user("i", password="x")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.MOVIE, title="Heat", facets=["crime"])
        Experience.objects.create(
            user=self.user, work=self.work, ended_at=timezone.now()
        )
        Opinion.objects.create(
            user=self.user, work=self.work, rating=4.5, tags=["night"]
        )
        self.client.force_login(self.user)

    def test_rewind_page_and_download(self):
        """The year page lists the film; the download is a bare attachment."""
        self.assertContains(self.client.get(reverse("ml_year_rewind")), "Heat")
        url = reverse("ml_rewind_year", args=[timezone.localdate().year])
        shared = self.client.get(url + "?download")
        self.assertIn("attachment", shared["Content-Disposition"])
        self.assertContains(shared, "Heat")
        self.assertNotContains(shared, "href=")
        self.assertContains(
            self.client.get(reverse("ml_rewind_year", args=[1990])), "Nothing logged"
        )

    def test_taste(self):
        """Media, facets and tags all carry the rating."""
        groups = {g["name"]: g["rows"] for g in insight.taste(self.user)}
        self.assertEqual(groups["Facets"][0]["label"], "crime")
        self.assertEqual(groups["Tags"][0]["average"], 4.5)
        self.assertContains(self.client.get(reverse("ml_taste")), "night")

    def test_achievement_table(self):
        """The table shows your rows only."""
        other = get_user_model().objects.create_user("o", password="x")  # noqa: S106
        for user, name in ((self.user, "Mine"), (other, "Theirs")):
            Achievement.objects.create(user=user, work=self.work, name=name)
        page = self.client.get(reverse("gp_achievements"))
        self.assertContains(page, "Mine")
        self.assertNotContains(page, "Theirs")

    def test_digest(self):
        """A release in a followed franchise is pushed once; no URL, no push."""
        new = Work.objects.create(
            kind=Kind.MOVIE,
            title="Heat 2",
            first_release_date=timezone.localdate() + timedelta(days=2),
        )
        franchise = Franchise.objects.create(name="Heat")
        for work in (self.work, new):
            FranchiseMembership.objects.create(franchise=franchise, work=work)
        Progress.objects.create(user=self.user, work=self.work, status="Completed")
        with patch("ledger.insight.send_user_notification") as send:
            self.assertEqual(insight.send_catch_up_digest([self.user]), 0)
            self.user.notification_urls = "json://localhost"
            self.assertEqual(insight.send_catch_up_digest([self.user]), 1)
        self.assertIn("Heat 2", send.call_args.args[3])
