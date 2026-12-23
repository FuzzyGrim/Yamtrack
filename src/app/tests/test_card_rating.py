from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Game, Item


class CardRatingTests(TestCase):
    """A tracked title can be rated straight from its card."""

    def test_star_control_on_the_grid_card(self):
        """The owner's grid card carries the rating choices."""
        user = get_user_model().objects.create_user("u", password="p")  # noqa: S106
        self.client.force_login(user)
        item = Item.objects.create(
            media_id="1", source="manual", media_type="game", title="G", image="x"
        )
        Game.objects.bulk_create([Game(user=user, item=item, status="Completed")])

        response = self.client.get(
            reverse("medialist", args=["u", "game"]), {"layout": "grid"}
        )

        self.assertContains(response, "ml-act-rate")
        self.assertContains(response, '<option value="4.0"')
