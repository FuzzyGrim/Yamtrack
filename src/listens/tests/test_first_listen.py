from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from listens.models import Listen


class FirstListenBadgeTests(TestCase):
    """Only the first play of a song is badged, and only for its owner."""

    def test_badge_marks_the_first_play_only(self):
        """Two plays give one badge; a visitor sees none."""
        user = get_user_model().objects.create_user(
            username="ears",
            password="p",  # noqa: S106
            profile_private=False,
        )
        for days in (2, 1):
            Listen.objects.create(
                user=user,
                artist="A",
                track="Song",
                name_key="a song",
                listened_at=timezone.now() - timedelta(days=days),
            )
        url = reverse("ml_music", args=["ears"])
        self.assertNotContains(self.client.get(url), "First listen")
        self.client.force_login(user)
        self.assertContains(self.client.get(url), "First listen", count=1)
