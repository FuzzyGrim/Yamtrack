from django.test import SimpleTestCase

from users import stylesheet


class PresetTests(SimpleTestCase):
    """Every preset is accepted by the sanitiser."""

    def test_presets_pass(self):
        """None raises."""
        for _name, css in stylesheet.PRESETS:
            self.assertIn(stylesheet.SCOPE, stylesheet.scope(css))
