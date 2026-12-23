# ruff: noqa: FBT003
"""Journal tells activity from edits; cards and rows show comments; comments delete."""

from datetime import UTC, datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import journal_kind
from app.models import Item, MediaTypes, Movie, Sources, Status


class ClassifyTests(TestCase):
    """classify() separates watching from editing."""

    def test_kinds(self):
        """Progress up and real statuses are activity; scores and notes are edits."""
        classify = journal_kind.classify
        movie = MediaTypes.MOVIE.value
        self.assertEqual(
            classify([{"field": "score", "old": 1, "new": 9}], False, movie), "edit"
        )
        self.assertEqual(
            classify([{"field": "notes", "old": "", "new": "x"}], False, movie), "edit"
        )
        self.assertEqual(
            classify(
                [
                    {
                        "field": "status",
                        "old": "Planning",
                        "new": Status.IN_PROGRESS.value,
                    }
                ],
                False,
                movie,
            ),
            "activity",
        )
        self.assertEqual(
            classify([{"field": "status", "new": Status.PLANNING.value}], True, movie),
            "added",
        )
        self.assertEqual(
            classify([{"field": "progress", "old": 3, "new": 5}], False, "game"),
            "activity",
        )
        self.assertEqual(
            classify([{"field": "progress", "old": 5, "new": 3}], False, "game"), "edit"
        )
        self.assertEqual(classify([], True, MediaTypes.EPISODE.value), "activity")
        self.assertEqual(classify([], False, MediaTypes.EPISODE.value), "edit")


class CardTests(TestCase):
    """The shared card and row show the comment and let the owner delete it."""

    def setUp(self):
        """Create a user with one commented movie."""
        patch = mock.patch(
            "app.providers.services.get_media_metadata",
            return_value={"max_progress": 1},
        )
        patch.start()
        self.addCleanup(patch.stop)
        self.user = get_user_model().objects.create_user("cards", password="p")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="none.svg",
        )
        self.movie = Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.COMPLETED.value,
            score=9,
            notes="Great heist film.",
            end_date=datetime(2026, 1, 2, tzinfo=UTC),
        )
        self.client.login(username="cards", password="p")  # noqa: S106
        self.url = reverse("medialist", args=["cards", MediaTypes.MOVIE.value])

    def test_grid_and_list_show_comment_without_type_label(self):
        """Both layouts show the comment; neither prints the type or a badge."""
        for layout, marker in (("grid", "ml-journal-grid"), ("table", "ml-row-card")):
            page = self.client.get(self.url, {"layout": layout})
            self.assertContains(page, marker)
            self.assertContains(page, "Great heist film.")
            self.assertContains(page, "clear")  # the delete-comment URL
            self.assertNotContains(page, "journal-badge")

    def test_comment_can_be_deleted_once_and_by_the_owner_only(self):
        """Posting to clear removes the comment; another user cannot."""
        url = reverse("clear_media_notes", args=["movie", self.movie.id])
        other = get_user_model().objects.create_user("other", password="p")  # noqa: S106
        self.client.login(username="other", password="p")  # noqa: S106
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.login(username="cards", password="p")  # noqa: S106
        self.assertEqual(self.client.post(url).status_code, 200)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.notes, "")
        self.assertIsNotNone(other.pk)
