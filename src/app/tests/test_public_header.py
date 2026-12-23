from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Sources
from lists.models import CustomList, CustomListItem


class PublicHeaderTests(TestCase):
    """Bio, safe links and four favourites per medium show on the public home."""

    def test_header_and_favourites(self):
        """Show the bio, drop unsafe links and cap favourites."""
        user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
            bio="Likes slow films",
            profile_private=False,
            profile_links="https://example.com/me\njavascript:alert(1)",
        )
        favourites = CustomList.objects.create(owner=user, name="Favourites")
        for number in range(5):
            item = Item.objects.create(
                media_id=str(number),
                source=Sources.MANUAL.value,
                media_type=MediaTypes.MOVIE.value,
                title=f"Film {number}",
                image="http://example.com/f.jpg",
            )
            CustomListItem.objects.create(custom_list=favourites, item=item)

        response = self.client.get(reverse("public_home", args=["u"]))

        self.assertContains(response, "Likes slow films")
        self.assertContains(response, "https://example.com/me")
        self.assertNotContains(response, "javascript:alert")
        self.assertEqual(len(response.context["favourites"]), 4)
