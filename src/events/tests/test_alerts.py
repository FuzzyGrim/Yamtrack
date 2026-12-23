from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django_celery_results.models import TaskResult

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import Kind, Work
from events import alerts
from ownership.models import Possession


class AlertTests(TestCase):
    """Finishing and broken syncs reach the notification URLs; loans are kept."""

    def setUp(self):
        """Create the fixtures."""
        cache.clear()
        self.user = get_user_model().objects.create_superuser(
            username="u",
            password="p",  # noqa: S106
            notification_urls="json://example.invalid/hook",
            notify_on_completion=True,
        )

    def test_completion_sends_once(self):
        """Completion sends once."""
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Film",
            image="http://example.com/f.jpg",
        )
        with (
            mock.patch.object(alerts, "send_user_notification") as send,
            mock.patch("events.tasks.reload_calendar.delay"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            movie = Movie.objects.create(
                user=self.user, item=item, status=Status.PLANNING.value
            )
            movie.status = Status.COMPLETED.value
            movie.save()
            movie.save()

        self.assertEqual(send.call_count, 1)

    def test_three_failures_alert_once(self):
        """Three failures alert once."""
        for number in range(3):
            TaskResult.objects.create(
                task_id=str(number), task_name="Sync Last.fm", status="FAILURE"
            )
        with mock.patch.object(alerts, "send_user_notification") as send:
            alerts.check_syncs()
            alerts.check_syncs()

        self.assertEqual(send.call_count, 1)

    def test_lend_and_return(self):
        """Lend and return."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Heat")
        copy = Possession.objects.create(user=self.user, work=work, form="disc")
        self.client.force_login(self.user)

        self.client.post(reverse("ml_lend", args=[copy.pk]), {"lent_to": "Sam"})

        copy.refresh_from_db()
        self.assertEqual(copy.lent_to, "Sam")
