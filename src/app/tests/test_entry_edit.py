from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Status
from lists.models import CustomList


def _movie(user, media_id, **fields):
    item = Item.objects.create(
        media_id=media_id,
        source="manual",
        media_type=MediaTypes.MOVIE.value,
        title=f"Film {media_id}",
        image="https://example.com/a.jpg",
    )
    fields.setdefault("status", Status.COMPLETED.value)
    return Movie.objects.create(item=item, user=user, **fields)


class EntryEditTests(TestCase):
    """A card can rename a title and fold a duplicate into another."""

    def setUp(self):
        """Two entries for the same film."""
        self.user = get_user_model().objects.create_user(username="edit")
        self.client.force_login(self.user)
        self.one = _movie(self.user, "1", score=8, notes="Loved it")
        self.two = _movie(self.user, "2")

    def test_a_chosen_name_survives_a_refresh(self):
        """Saving the provider's title again does not undo the rename."""
        self.client.post(
            reverse("ml_item_rename"),
            {"item_id": self.one.item_id, "title": "My name"},
        )
        item = Item.objects.get(pk=self.one.item_id)
        item.title = "Provider name"
        item.save(update_fields=["title"])
        self.assertEqual(Item.objects.get(pk=item.pk).title, "My name")

    def test_merging_keeps_score_and_notes(self):
        """The kept entry takes what it was missing; the duplicate goes."""
        shelf = CustomList.objects.create(owner=self.user, name="Shelf")
        shelf.add_item(self.one.item)
        self.client.post(
            reverse("ml_item_merge"),
            {"item_id": self.one.item_id, "target": self.two.item_id},
        )
        self.assertFalse(Movie.objects.filter(item=self.one.item).exists())
        kept = Movie.objects.get(item=self.two.item)
        self.assertEqual((kept.score, kept.notes), (8, "Loved it"))
        self.assertEqual(list(shelf.items.all()), [self.two.item])

    def test_another_persons_title_is_not_mine_to_rename(self):
        """Somebody who does not track it gets nothing."""
        other = get_user_model().objects.create_user(username="other")
        self.client.force_login(other)
        response = self.client.post(
            reverse("ml_item_rename"),
            {"item_id": self.one.item_id, "title": "Theirs"},
        )
        self.assertEqual(response.status_code, 404)
