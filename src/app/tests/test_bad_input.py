from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from integrations.imports.helpers import row_label


class BadInputTests(TestCase):
    """Broken requests and files are answered, not crashed on."""

    def setUp(self):
        """Create the fixtures."""
        self.user = get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
        )
        self.client.force_login(self.user)

    def test_missing_fields_are_400(self):
        """Missing fields are 400."""
        for name in ("media_save", "episode_save", "media_delete"):
            self.assertEqual(self.client.post(reverse(name)).status_code, 400, name)

    def test_bad_numbers_are_400(self):
        """Bad numbers are 400."""
        response = self.client.post(
            reverse("episode_save"),
            {
                "media_id": "1",
                "source": "tmdb",
                "season_number": "x",
                "episode_number": "1",
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_junk_upload_is_a_message(self):
        """Junk upload is a message."""
        junk = SimpleUploadedFile("a.jsonl", b"\x00\xff not json")

        response = self.client.post(
            reverse("ml_data"),
            {"action": "import_jsonl", "file": junk},
            follow=True,
        )

        self.assertContains(response, "could not be read")

    def test_row_label_never_dumps_the_row(self):
        """Row label never dumps the row."""
        self.assertEqual(row_label({"Title": "Hades", "x": "secret"}), "Hades")
        self.assertNotIn("secret", row_label({"x": "secret"}))
