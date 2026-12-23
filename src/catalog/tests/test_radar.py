from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from catalog.models import CreatorFollow, Credit, Work


@override_settings(TMDB_API="test")
class RadarTests(TestCase):
    """Following a creator brings their recent releases, mocked providers."""

    def setUp(self):
        """One director with one new film in the catalog."""
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="radar",
            password="p",  # noqa: S106
        )
        self.client.force_login(self.user)
        self.today = timezone.localdate()
        work = Work.objects.create(
            kind="movie", title="Local film", first_release_date=self.today
        )
        Credit.objects.create(work=work, name="Ann Lee", key="ann lee", role="director")

    def test_follow_toggles_and_radar_lists_new_releases(self):
        """Old films stay out, new and announced ones show, a repeat is one row."""
        self.client.post(reverse("ml_follow_creator", args=["Ann Lee"]))
        self.assertTrue(CreatorFollow.objects.filter(user=self.user).exists())
        later = (self.today + timedelta(days=30)).isoformat()
        credit = {"job": "Director", "media_type": "movie"}
        answers = [
            {"results": [{"id": 1}]},
            {
                "crew": [
                    {**credit, "id": 2, "title": "Coming film", "release_date": later},
                    {**credit, "id": 3, "title": "Old", "release_date": "1999-01-01"},
                    {**credit, "id": 4, "title": "Local film", "release_date": later},
                ]
            },
        ]
        with patch("app.providers.services.api_request", side_effect=answers):
            response = self.client.get(reverse("ml_radar"))
        self.assertEqual(
            [r["title"] for r in response.context["rows"]],
            ["Coming film", "Local film"],
        )
        self.client.post(reverse("ml_follow_creator", args=["Ann Lee"]))
        self.assertFalse(CreatorFollow.objects.filter(user=self.user).exists())

    def test_provider_failure_is_said_not_raised(self):
        """A dead provider still leaves the page and the local rows."""
        CreatorFollow.objects.create(user=self.user, name="Ann Lee", key="ann lee")
        with patch("app.providers.services.api_request", side_effect=KeyError):
            response = self.client.get(reverse("ml_radar"))
        self.assertEqual(response.context["failed"], ["Ann Lee"])
        self.assertContains(response, "Local film")
