"""Every template must compile; a missing load or endif fails here, not on a page."""

from pathlib import Path

from django.template import TemplateSyntaxError
from django.template.loader import get_template
from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]


class TemplateCompileTests(SimpleTestCase):
    """Compile all templates in the project."""

    def test_all_templates_compile(self):
        """No template raises a syntax error (invalid filter, unclosed tag...)."""
        broken = []
        for path in ROOT.rglob("templates/**/*.html"):
            name = path.as_posix().split("/templates/", 1)[1]
            try:
                get_template(name)
            except TemplateSyntaxError as err:
                broken.append(f"{name}: {err}")
        self.assertEqual(broken, [])
