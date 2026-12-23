"""The calendar key opens the two feeds and nothing else."""

import logging

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apikeys import access
from apikeys.auth import resolve_key
from apikeys.models import ApiKey
from apikeys.redact import RedactKeys
from apikeys.scopes import CALENDAR_SCOPE

FEEDS = ("download_calendar", "ml_plans_ics")


class CalendarKeyTests(TestCase):
    """Issue, use, refuse, revoke and regenerate calendar keys."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user(
            username="cal",
            password="pw12345678",  # noqa: S106
        )
        self.client.force_login(self.user)

    def create(self, **data):
        """Press the button; return the two links shown once."""
        page = self.client.post(reverse("apikeys_calendar"), data, follow=True)
        return [url for _, url in page.context["calendar_feeds"]]

    def test_links_work_and_are_shown_once(self):
        """Both links answer without a session and never show again."""
        urls = self.create()
        self.assertEqual(len(urls), 3)
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.user)
        again = self.client.get(reverse("apikeys_settings"))
        self.assertEqual(again.context["calendar_feeds"], [])

    def test_regenerate_and_revoke(self):
        """A new link stops the old one; revoke stops all."""
        old = self.create()
        new = self.create()
        self.assertEqual(self.client.get(old[0]).status_code, 401)
        self.assertEqual(self.client.get(new[0]).status_code, 200)
        self.create(action="revoke")
        for url in new:
            self.assertEqual(self.client.get(url).status_code, 401)

    def test_feeds_refuse_other_credentials(self):
        """The account token and ordinary keys do not open the feeds."""
        _, other = ApiKey.issue(self.user, "full", ["library:read", "profile:read"])
        for credential in (self.user.token, other):
            for name in FEEDS:
                url = reverse(name, args=[credential])
                self.assertEqual(self.client.get(url).status_code, 401, name)

    def test_calendar_key_refused_elsewhere(self):
        """The key is no API, scrobble or command credential."""
        _, key = ApiKey.issue(self.user, "cal", [CALENDAR_SCOPE])
        self.client.logout()
        self.assertIsNone(resolve_key(key))
        with self.assertRaises(access.AccessError):
            access.resolve(self.user, key)
        header = {"HTTP_AUTHORIZATION": f"Token {key}"}
        for url in (
            reverse("apikeys_whoami"),
            reverse("apikeys_collection"),
            "/api/v1/calendar/",
        ):
            self.assertIn(self.client.get(url, **header).status_code, (401, 403), url)
        response = self.client.post(reverse("jellyfin_webhook", args=[key]))
        self.assertEqual(response.status_code, 401)

    def test_api_cannot_grant_the_scope(self):
        """Only the calendar button makes calendar keys."""
        response = self.client.post(
            reverse("apikeys_collection"),
            {"name": "x", "scopes": [CALENDAR_SCOPE]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_keys_are_redacted_from_logs(self):
        """A feed URL logged on an error loses its key."""
        _, key = ApiKey.issue(self.user, "cal", [CALENDAR_SCOPE])
        record = logging.LogRecord(
            "django.request", 30, "", 0, "Unauthorized: %s", (f"/c/{key}",), None
        )
        RedactKeys().filter(record)
        self.assertNotIn(key, record.getMessage())
        self.assertIn("redacted", record.getMessage())
        with self.assertLogs("django.request", "WARNING") as logs:
            self.client.get(reverse("download_calendar", args=[key + "x"]))
        self.assertNotIn(key, "".join(logs.output))
