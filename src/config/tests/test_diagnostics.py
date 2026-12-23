import logging
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from config import diagnostics

# joined while running: a value written out in the source would count as code
PRIVATE = tuple(
    "".join(parts)
    for parts in (
        ("Zzsecret", " Title"),
        ("zzperson", "@example.com"),
        ("mlk_0a1b2c3d", "_zzkeyzz"),
        ("/home", "/zzhome/film.mkv"),
        ("10.20", ".30.40"),
        ("zz", "username"),
    )
)
logger = logging.getLogger("app.views")


def fail(kind, message):
    """Raise, so the logged exception has a traceback."""
    raise kind(message)


class ProblemReportTests(TestCase):
    """The report says what broke and never whose data it broke on."""

    def setUp(self):
        """Log to a throwaway file."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "d.jsonl"
        override = self.settings(DIAGNOSTICS_FILE=self.file)
        override.enable()
        self.addCleanup(override.disable)
        user = get_user_model().objects.create_user(PRIVATE[5], password="1")  # noqa: S106
        self.client.force_login(user)

    def test_values_never_reach_the_file_or_the_report(self):
        """Messages, arguments and exception text are all dropped."""
        for value in PRIVATE:
            logger.warning(value)
            logger.error("Could not save %s", value)
            try:
                fail(ValueError, value)
            except ValueError:
                logger.exception("Save failed")
        try:
            fail(TypeError, f"bad value {PRIVATE[1]} {PRIVATE[3]} {PRIVATE[4]}")
        except TypeError:
            logger.exception("Save failed")

        everything = self.file.read_text() + diagnostics.report()

        for value in PRIVATE:
            self.assertNotIn(value, everything)
        report = diagnostics.report()
        self.assertIn("what: Could not save %s", report)
        self.assertIn("what: Save failed", report)
        self.assertIn("ValueError", report)
        self.assertIn("TypeError: bad value ... ... ...", report)
        self.assertIn("config/tests/test_diagnostics.py:", report)
        self.assertIn("## 6x", report)  # one line each, repeats counted

    def test_an_error_passed_as_an_argument_keeps_its_type(self):
        """Most warnings hand the exception over instead of its traceback."""
        try:
            fail(ValueError, PRIVATE[0])
        except ValueError as error:
            logger.warning("Sync failed: %s", error)

        report = diagnostics.report()

        self.assertIn("ValueError\n", report)
        self.assertNotIn(PRIVATE[0], report)

    def test_a_failed_request_names_the_route_not_the_address(self):
        """The pattern is enough to find the view."""
        self.client.post(f"{reverse('problem_report')}?q={PRIVATE[5]}")

        report = diagnostics.report()

        self.assertIn("request: POST /settings/report -> 405", report)
        self.assertNotIn(PRIVATE[5], report)

    def test_browser_errors_keep_only_kind_and_place(self):
        """Anything else a browser sends is ignored."""
        url = reverse("client_error")
        self.client.post(
            url,
            {"name": "TypeError", "file": "/static/js/x.js", "line": "12"},
            headers={"referer": "http://testserver/settings/advanced"},
        )
        self.client.post(url, {"name": PRIVATE[0], "file": PRIVATE[3], "line": "1"})

        report = diagnostics.report()

        self.assertIn(
            "Browser TypeError at /static/js/x.js:12 on /settings/advanced", report
        )
        for value in PRIVATE:
            self.assertNotIn(value, report)

    def test_page_and_download(self):
        """The same text is shown and downloaded, and only when signed in."""
        logger.error("Save failed")

        page = self.client.get(reverse("advanced"))
        download = self.client.get(reverse("problem_report"))

        self.assertContains(page, "what: Save failed")
        self.assertContains(download, "what: Save failed")
        self.assertIn("attachment", download["Content-Disposition"])
        self.client.logout()
        self.assertEqual(self.client.get(reverse("problem_report")).status_code, 302)
