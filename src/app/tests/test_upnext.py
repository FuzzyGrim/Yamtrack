from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app import upnext
from app.models import Anime, Item, MediaTypes, Sources, Status
from events.models import Event


class UpNextTests(TestCase):
    """Aired but unwatched episodes are counted; coming ones are listed."""

    def test_behind_and_airing(self):
        """Count what aired past the progress and list this week."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.ANIME.value,
            title="Show",
            image="http://example.com/s.jpg",
        )
        with mock.patch("events.tasks.reload_calendar.delay"):
            Anime.objects.create(
                user=user, item=item, status=Status.IN_PROGRESS.value, progress=1
            )
        now = timezone.now()
        for number, offset in ((1, -14), (2, -7), (3, -1), (4, 2)):
            Event.objects.create(
                item=item, content_number=number, datetime=now + timedelta(offset)
            )

        row = upnext.up_next(user)[0]

        self.assertEqual((row["next"], row["behind"]), (2, 2))
        self.assertEqual([e.content_number for e in upnext.airing(user)], [4])
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("home")), "Up next")
