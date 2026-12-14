"""The Grid view uses journal-style cards: poster left, text right."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Game, Item, MediaTypes, Status


class JournalStyleGrid(TestCase):
    """Grid markup carries the journal classes; status text sits under the title."""

    def setUp(self):
        """Create a user with one game."""
        self.user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(self.user)
        item = Item.objects.create(
            media_id="9",
            source="manual",
            media_type=MediaTypes.GAME.value,
            title="Hades",
            image="x",
        )
        Game.objects.create(item=item, user=self.user, status=Status.IN_PROGRESS.value)

    def test_grid_uses_journal_classes(self):
        """The list page marks the grid and each card."""
        page = self.client.get(
            reverse("medialist", args=["u", "game"]), {"layout": "grid"}
        )
        self.assertContains(page, "ml-journal-grid")
        self.assertContains(page, "ml-journal-card")
        self.assertContains(page, "ml-journal-poster")
        self.assertContains(page, "ml-journal-text")
