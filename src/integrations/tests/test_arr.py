from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from integrations import arr


@override_settings(RADARR_URL="http://radarr.invalid", SEERR_URL="http://seerr.invalid")
class ArrTests(TestCase):
    """The status line reads Radarr; the button posts to Seerr."""

    def test_missing_then_requested(self):
        """An unknown film offers a request, and a superuser can send it."""
        self.client.force_login(
            get_user_model().objects.create_superuser(
                username="u",
                password="p",  # noqa: S106
            )
        )
        url = reverse("arr_status", args=["movie", "949"])
        with mock.patch.object(arr, "_get", return_value=[]):
            self.assertContains(self.client.get(url), "Request")
            with mock.patch("requests.post") as post:
                self.assertContains(self.client.post(url), "Requested.")

        self.assertEqual(
            post.call_args.kwargs["json"], {"mediaType": "movie", "mediaId": 949}
        )
