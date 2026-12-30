from django.test import SimpleTestCase
from django.utils.safestring import SafeString

from users.templatetags import user_tags


class SourceDisplayTests(SimpleTestCase):
    """Tests for the source_display template tag."""

    def test_every_source_shows_its_name_and_logo(self):
        """Test the name and logo of each source are rendered as HTML."""
        for source, info in user_tags.SOURCES_CONFIG.items():
            with self.subTest(source=source):
                result = user_tags.source_display(source)

                self.assertIsInstance(result, SafeString)
                self.assertInHTML(
                    f'<h4 class="font-medium">{info["name"]}</h4>', result
                )
                self.assertIn(f'src="{info["logo"]}"', result)

    def test_unknown_source_shows_nothing(self):
        """Test a source without a config renders nothing."""
        self.assertEqual(user_tags.source_display("unknown"), "")
