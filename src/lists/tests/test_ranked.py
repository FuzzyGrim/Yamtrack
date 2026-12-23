from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, Sources
from lists.models import CustomList


class RankedListTests(TestCase):
    """A ranked list keeps the order it was dragged into."""

    def test_saved_order_is_shown_and_api_ids_stay(self):
        """Saved order is shown and API ids stay."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(user)
        ranked = CustomList.objects.create(name="Top", owner=user, ranked=True)
        items = [
            Item.objects.create(
                media_id=str(n),
                source=Sources.MANUAL.value,
                media_type="movie",
                title=f"Film {n}",
                image="http://example.com/i.jpg",
            )
            for n in (1, 2, 3)
        ]
        for row in items:
            ranked.add_item(row)
        order = [items[2].id, items[0].id, items[1].id]

        response = self.client.post(
            reverse("list_order", args=[ranked.id]), {"ids": order}
        )

        self.assertEqual(response.status_code, 204)
        page = self.client.get(reverse("list_detail", args=[ranked.id]))
        self.assertEqual([i.id for i in page.context["items"]], order)
        self.assertTrue(page.context["can_drag"])
        self.assertEqual(ranked.customlistitem_set.get(item=items[2]).list_item_id, 2)
