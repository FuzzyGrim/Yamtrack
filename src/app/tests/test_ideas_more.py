from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.models import Kind, Work
from ledger import mcp_rpc
from ledger.models import Progress, SavedView
from listens import ingest
from relations.models import Franchise, FranchiseMembership


class MoreIdeasTests(TestCase):
    """Franchise pages, saved views, prompts and the listening clock answer."""

    def setUp(self):
        """Create a public user."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
            profile_private=False,
        )

    def test_public_franchise_shows_progress_and_gaps(self):
        """Tracked members link; others say not tracked."""
        node = Franchise.objects.create(name="Saga")
        seen = Work.objects.create(kind=Kind.MOVIE, title="Saga One")
        other = Work.objects.create(kind=Kind.MOVIE, title="Saga Two")
        for work in (seen, other):
            FranchiseMembership.objects.create(franchise=node, work=work)
        Progress.objects.create(user=self.user, work=seen, status="Completed")

        response = self.client.get(reverse("public_franchise", args=["u", node.pk]))

        self.assertContains(response, "1 / 2")
        self.assertContains(response, "not tracked")

    def test_saved_view_prompt_and_clock(self):
        """A saved view is in the menu, the prompt fills, the clock draws."""
        SavedView.objects.create(
            user=self.user, media_type="movie", name="Sofa picks", url="/x?y=1"
        )
        with mock.patch("listens.outbox._kick"):
            ingest.record(self.user, "manual", "1", timezone.now(), "A", "B")
        self.client.force_login(self.user)

        page = self.client.get(reverse("journal_overview"))
        reply = mcp_rpc.handle(
            self.user,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "prompts/get",
                "params": {"name": "log", "arguments": {"what": "Heat"}},
            },
        )

        self.assertContains(page, "Sofa picks")
        self.assertContains(page, "Listening clock")
        self.assertIn("Heat", reply["result"]["messages"][0]["content"]["text"])

    def test_feed_day_link(self):
        """A heat map day filters the feed."""
        item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="http://example.com/h.jpg",
        )
        with mock.patch("events.tasks.reload_calendar.delay"):
            Movie.objects.create(
                user=self.user,
                item=item,
                status=Status.COMPLETED.value,
                end_date=timezone.now(),
            )
        self.client.force_login(self.user)

        response = self.client.get(reverse("journal"))

        self.assertContains(response, "?start-date=")
