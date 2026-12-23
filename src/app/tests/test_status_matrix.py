"""Every medium, every status move, through the real save view."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import config
from app.forms import get_form_class
from app.mixins import disable_fetch_releases
from app.models import NO_END_STATUSES, Item, MediaTypes

START = "2024-05-01"
STALE_END = "2024-01-01"  # before the start


class StatusMatrix(TestCase):
    """Each status a type offers can be reached from each other one."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user("m", password="p")  # noqa: S106
        self.client.force_login(self.user)

    def _instance(self, media_type):
        """Create a manual item of this type on the user's list."""
        item = Item.objects.create(
            media_id=media_type,
            source="manual",
            media_type=media_type,
            title=media_type,
            image="x",
            season_number=1 if media_type == MediaTypes.SEASON.value else None,
        )
        model = get_form_class(media_type)._meta.model
        extra = {}
        if media_type == MediaTypes.SEASON.value:
            tv_item = Item.objects.create(
                media_id=media_type,
                source="manual",
                media_type=MediaTypes.TV.value,
                title="show",
                image="x",
            )
            tv_model = get_form_class(MediaTypes.TV.value)._meta.model
            extra["related_tv"] = tv_model.objects.create(
                item=tv_item, user=self.user, status="Planning"
            )
        return model.objects.create(
            item=item, user=self.user, status="Planning", **extra
        )

    def test_every_status_move_saves(self):
        """No move is refused, and a status without an end keeps no end date."""
        for media_type in MediaTypes.values:
            if media_type == MediaTypes.EPISODE.value:  # episodes have no status
                continue
            with self.subTest(media_type=media_type), disable_fetch_releases():
                media = self._instance(media_type)
                statuses = [value for value, _ in config.statuses_for(media_type)]
                fields = get_form_class(media_type)._meta.fields
                for before in statuses:
                    for after in statuses:
                        type(media).objects.filter(pk=media.pk).update(status=before)
                        self._move(media, media_type, fields, before, after)

    def _move(self, media, media_type, fields, before, after):
        data = {
            "media_type": media_type,
            "source": "manual",
            "media_id": media_type,
            "instance_id": media.pk,
            "season_number": media.item.season_number or "",
            "status": after,
            "notes": "",
            "next": "/",
        }
        if "progress" in fields:
            data["progress"] = "0"
        if "start_date" in fields:
            data["start_date"] = START
        if "end_date" in fields and after in NO_END_STATUSES:
            data["end_date"] = STALE_END
        response = self.client.post(reverse("media_save"), data)
        self.assertEqual(response.status_code, 302, (before, after))
        media.refresh_from_db()
        self.assertEqual(media.status, after, (before, after))
        if "end_date" in fields and after in NO_END_STATUSES:
            self.assertIsNone(media.end_date, (before, after))
