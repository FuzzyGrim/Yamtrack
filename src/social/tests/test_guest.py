from unittest import mock

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Sources, Status
from social import guest
from social.models import GiftClaim, GuestRating


class GuestTests(TestCase):
    """Guests rate by signed link; gifts are hidden from the owner."""

    def setUp(self):
        """Create a public user planning one film."""
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
            profile_private=False,
        )
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Heat",
            image="http://example.com/h.jpg",
        )
        with mock.patch("events.tasks.reload_calendar.delay"):
            Movie.objects.create(
                user=self.user, item=self.item, status=Status.PLANNING.value
            )

    def test_guest_rating_needs_the_signed_link(self):
        """A made up token is not found; a real one stores the score."""
        self.assertEqual(self.client.get("/rate/nonsense").status_code, 404)
        token = signing.dumps([self.user.pk, self.item.pk], salt=guest.SALT)
        url = reverse("guest_rate", args=[token])

        self.client.post(url, {"name": "Sam", "score": "8"})
        self.client.post(url, {"name": "Sam", "score": "80"})

        self.assertEqual(list(GuestRating.objects.values_list("score")), [(8,)])

    def test_claim_shows_to_visitors_not_the_owner(self):
        """A claim is visible to others only."""
        url = reverse("public_wishlist", args=["u"])
        self.client.post(url, {"item": str(self.item.pk)})

        self.assertEqual(GiftClaim.objects.count(), 1)
        self.assertContains(self.client.get(url), "Claimed")
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(url), "Claimed")
