from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Movie, Sources, Status
from catalog.backfill import work_for_item
from social import privacy


class OnlyMeTests(TestCase):
    """The private choice leaves the public pages; the default stays as before."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.user.profile_private = False
        self.user.save(update_fields=["profile_private"])
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.MOVIE.value,
            title="Secret Film",
        )
        Movie.objects.create(
            item=self.item,
            user=self.user,
            status=Status.COMPLETED.value,
            notes="my secret note",
        )
        self.work = work_for_item(self.item)

    def home(self):
        """Home."""
        return self.client.get(reverse("public_home", args=["u"])).content.decode()

    def test_default_shows_and_only_me_hides(self):
        """Default shows and only me hides."""
        self.assertIn("Secret Film", self.home())

        privacy.set_entry(self.user, self.work, privacy.ENTRY, "private")

        self.assertNotIn("Secret Film", self.home())

    def test_the_form_offers_both(self):
        """The form offers both."""
        values = [v for v, _l in privacy.form_rows(self.user, self.work)[0]["choices"]]

        self.assertEqual(values[:2], ["", "private"])
