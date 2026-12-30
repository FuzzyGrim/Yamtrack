import csv
from io import StringIO

from app.models import Movie

from .base import YamtrackApiTestCase


class ExportCsvTests(YamtrackApiTestCase):
    """Tests for the CSV export endpoint."""

    def _export(self, headers):
        response = self.call_api("get", "api_me_export_csv", headers=headers)
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content).decode("utf-8")
        return response, list(csv.DictReader(StringIO(content)))

    def test_get_downloads_the_csv_of_the_user(self):
        """The response should be a CSV attachment with the tracked media."""
        response, rows = self._export(self.auth_headers)

        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertTrue(response["Content-Disposition"].startswith("attachment;"))
        self.assertIn("media_id", rows[0])
        expected = set(
            Movie.objects.filter(user=self.user1).values_list("item__title", flat=True),
        )
        self.assertTrue(expected)
        exported = {row["title"] for row in rows if row["media_type"] == "movie"}
        self.assertEqual(exported, expected)

    def test_get_exports_only_the_media_of_the_user(self):
        """Media tracked by other users should not be in the file."""
        _, rows = self._export(self.auth_headers2)

        user2_movies = set(
            Movie.objects.filter(user=self.user2).values_list("item__title", flat=True),
        )
        exported = {row["title"] for row in rows if row["media_type"] == "movie"}
        self.assertEqual(exported, user2_movies)
        self.assertNotEqual(
            exported,
            set(
                Movie.objects.filter(user=self.user1).values_list(
                    "item__title",
                    flat=True,
                ),
            ),
        )

    def test_get_requires_authentication(self):
        """Requests without a valid token should return 401."""
        for headers in ({}, self.invalid_auth_headers):
            with self.subTest(headers=headers):
                response = self.call_api("get", "api_me_export_csv", headers=headers)

                self.assertEqual(response.status_code, 401)
