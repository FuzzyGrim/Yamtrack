import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase


class ExportPublicTests(TestCase):
    """The public home is written as a file."""

    def test_home_page_is_exported(self):
        """One public user gives at least an index page."""
        get_user_model().objects.create_user(
            username="u",
            password="p",  # noqa: S106
            profile_private=False,
        )
        with tempfile.TemporaryDirectory() as folder:
            call_command("export_public", "u", out=folder, stdout=StringIO())
            page = Path(folder, "u", "u", "index.html")
            self.assertIn("<html", page.read_text())
