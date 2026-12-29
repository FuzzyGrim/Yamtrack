from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import translation

from app.models import MediaTypes
from integrations.exports import LIST_ROW_TYPE
from integrations.tasks import format_import_message, import_media


class FormatImportMessageTests(SimpleTestCase):
    """Test the summary of an import."""

    def test_lists_are_included(self):
        """Test lists are mentioned with and without media."""
        movies = MediaTypes.MOVIE.value
        messages = (
            ({LIST_ROW_TYPE: 1}, "Imported 1 list."),
            ({LIST_ROW_TYPE: 2, movies: 5}, "Imported 2 lists and 5 Movies."),
            ({}, "No media was imported."),
        )

        for counts, message in messages:
            with self.subTest(counts=counts):
                self.assertEqual(format_import_message(counts), message)


class ImportMediaLanguageTests(TestCase):
    """Test import tasks build their messages in the user's language."""

    def setUp(self):
        """Create a user with Italian as the saved language."""
        self.user = get_user_model().objects.create_user(
            username="test",
            password="12345",  # noqa: S106
            language="it-it",
        )

    @patch("integrations.tasks.events.tasks.reload_calendar.delay")
    def test_summary_in_user_language(self, _mock_reload_calendar):
        """Test the import summary is translated to the user's language."""

        def importer(_identifier, _user, _mode):
            return {}, None

        result = import_media(importer, "identifier", self.user.id, "new")

        with translation.override("it-it"):
            expected = translation.gettext("No media was imported.")
        self.assertNotEqual(expected, "No media was imported.")
        self.assertEqual(result, expected)

    @patch("integrations.tasks.events.tasks.reload_calendar.delay")
    def test_importer_runs_in_user_language(self, _mock_reload_calendar):
        """Test the importer runs with the user's language active."""
        active_languages = []
        language_before = translation.get_language()

        def importer(_identifier, _user, _mode):
            active_languages.append(translation.get_language())
            return {}, None

        import_media(importer, "identifier", self.user.id, "new")

        self.assertEqual(active_languages, ["it-it"])
        self.assertEqual(translation.get_language(), language_before)
