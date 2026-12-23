from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Status


class WhyTests(TestCase):
    """A number can list the changes that made it, to its owner only."""

    def setUp(self):
        """One film rated twice."""
        users = get_user_model().objects
        self.owner = users.create_user(username="why", password="p")  # noqa: S106
        self.other = users.create_user(username="nosy", password="p")  # noqa: S106
        item = Item.objects.create(
            media_id="1",
            source="manual",
            media_type=MediaTypes.MOVIE.value,
            title="Film",
            image="x",
        )
        self.movie = Movie.objects.create(
            item=item, user=self.owner, status=Status.COMPLETED.value, score=5
        )
        self.movie.score = 8
        self.movie.save()
        self.url = reverse("ml_why", args=["movie", self.movie.pk, "score"])

    def test_owner_sees_each_change(self):
        """Newest first, both values."""
        self.client.force_login(self.owner)
        rows = self.client.get(self.url).context["rows"]
        self.assertEqual([float(r[1]) for r in rows], [8.0, 5.0])

    def test_others_and_unknown_fields_are_refused(self):
        """Somebody else's entry and any other column are a 404."""
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_login(self.owner)
        url = reverse("ml_why", args=["movie", self.movie.pk, "notes"])
        self.assertEqual(self.client.get(url).status_code, 404)
