from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase


class PublicSwitchApiTests(APITestCase):
    """The public API follows Settings, Public pages."""

    def test_switched_off_sections_are_gone(self):
        """A section that is off answers 404 to a visitor."""
        users = get_user_model().objects
        owner = users.create_user(username="owner", profile_private=False)
        owner.public_off = ["home", "library", "shared"]
        owner.save(update_fields=["public_off"])
        self.client.force_authenticate(users.create_user(username="visitor"))
        base = f"/api/v1/users/{owner.username}/"
        for url in (base, f"{base}library/", f"{base}shared/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
