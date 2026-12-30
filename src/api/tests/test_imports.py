from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from .base import YamtrackApiTestCase
from .schema_validation import assert_response_matches_schema

IMPORTS = {
    "api_me_import_source_goodreads": ("import_goodreads", "goodreads.csv"),
    "api_me_import_source_hltb": ("import_hltb", "hltb.csv"),
    "api_me_import_source_imdb": ("import_imdb", "imdb.csv"),
    "api_me_import_source_netflix": ("import_netflix", "netflix.csv"),
    "api_me_import_source_trakt_export": ("import_trakt", "trakt.zip"),
    "api_me_import_source_yamtrack": ("import_yamtrack", "yamtrack.csv"),
}


class ImportFileTests(YamtrackApiTestCase):
    """Tests for the file import endpoints."""

    def _post(self, url_name, data, headers=None):
        """Post a multipart body to an import endpoint."""
        response = self.client.post(
            reverse(url_name),
            data=data,
            **(self.auth_headers if headers is None else headers),
        )
        assert_response_matches_schema(self, response)
        return response

    def _file(self, name):
        return SimpleUploadedFile(name, b"media_id,title\n1,Movie\n")

    def test_post_queues_the_import_of_the_uploaded_file(self):
        """Each endpoint should queue its task for the user with the file."""
        for url_name, (task_name, filename) in IMPORTS.items():
            with (
                self.subTest(url_name=url_name),
                patch(f"integrations.tasks.{task_name}.delay") as delay,
            ):
                delay.return_value = MagicMock(id="task-1")

                response = self._post(
                    url_name,
                    {"file": self._file(filename), "mode": "overwrite"},
                )

                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json(), {"task_id": "task-1"})
                delay.assert_called_once()
                kwargs = delay.call_args.kwargs
                self.assertEqual(kwargs["user_id"], self.user1.id)
                self.assertEqual(kwargs["mode"], "overwrite")
                self.assertEqual(kwargs["file"].name, filename)

    def test_post_defaults_to_the_new_mode(self):
        """A missing mode should import only the new items, like the web UI default."""
        with patch("integrations.tasks.import_yamtrack.delay") as delay:
            delay.return_value = MagicMock(id="task-1")

            response = self._post(
                "api_me_import_source_yamtrack",
                {"file": self._file("yamtrack.csv")},
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(delay.call_args.kwargs["mode"], "new")

    def test_post_rejects_a_missing_file_or_invalid_mode(self):
        """A missing file or an unknown mode should return 400 without queueing."""
        bodies = {
            "no file": {"mode": "new"},
            "invalid mode": {"file": self._file("yamtrack.csv"), "mode": "merge"},
        }
        for label, body in bodies.items():
            with (
                self.subTest(label),
                patch("integrations.tasks.import_yamtrack.delay") as delay,
            ):
                response = self._post("api_me_import_source_yamtrack", body)

                self.assertEqual(response.status_code, 400)
                delay.assert_not_called()

    def test_post_requires_authentication(self):
        """Requests without a valid token should return 401 and queue nothing."""
        for url_name, (task_name, filename) in IMPORTS.items():
            for headers in ({}, self.invalid_auth_headers):
                with (
                    self.subTest(url_name=url_name, headers=headers),
                    patch(f"integrations.tasks.{task_name}.delay") as delay,
                ):
                    response = self._post(
                        url_name,
                        {"file": self._file(filename)},
                        headers=headers,
                    )

                    self.assertEqual(response.status_code, 401)
                    delay.assert_not_called()
