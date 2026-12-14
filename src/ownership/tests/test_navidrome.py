from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from catalog.models import Kind, Work
from ownership import navidrome
from ownership.models import Availability


class NavidromeTests(TestCase):
    """The album mirror is idempotent and never touches ownership."""

    def setUp(self):
        """Create a user."""
        self.user = get_user_model().objects.create_user("n", password="p")  # noqa: S106

    def test_mirror_and_removal(self):
        """Albums become available; ones that vanish from the server are dropped."""
        Work.objects.create(kind=Kind.ALBUM, title="Souvlaki")
        first = [{"id": "a1", "name": "Souvlaki"}, {"id": "a2", "name": "Pygmalion"}]
        self.assertEqual(navidrome.mirror(self.user, first)["created"], 1)
        navidrome.mirror(self.user, first)
        self.assertEqual(Availability.objects.count(), 2)
        result = navidrome.mirror(self.user, first[:1])
        self.assertEqual(result["removed"], 1)

    def test_refusal_is_an_error_not_a_retry(self):
        """A non-ok Subsonic reply raises once."""
        get = mock.Mock()
        get.return_value.json.return_value = {
            "subsonic-response": {"status": "failed", "error": {"message": "Wrong"}}
        }
        with (
            override_settings(NAVIDROME_URL="http://n", NAVIDROME_API_KEY="k"),
            self.assertRaises(ValueError),
        ):
            navidrome.fetch_albums(get)
        self.assertEqual(get.call_count, 1)
