from unittest import SkipTest
from unittest.mock import patch

import requests
from django.test import SimpleTestCase

from app.tests.hardcover_limit import HOST, hardcover_or_skip


def answer(status):
    """Stand in for the network: every request gets this status."""

    def send(_self, _adapter_request, **_options):
        response = requests.Response()
        response.status_code = status
        return response

    return patch("requests.adapters.HTTPAdapter.send", send)


def ask(host):
    """Make one request and fail on a bad status, as a provider does."""
    requests.get(f"https://{host}/v1/graphql", timeout=1).raise_for_status()


class HardcoverLimit(SimpleTestCase):
    """Only Hardcover's "too many requests" turns into a skip."""

    def test_refused_is_skipped_even_when_swallowed(self):
        """An importer that swallows the refusal is still skipped."""
        with answer(429), self.assertRaises(SkipTest), hardcover_or_skip():
            requests.get(f"https://{HOST}/v1/graphql", timeout=1)

    def test_other_failures_still_fail(self):
        """A server error, or another site's limit, stays a failure."""
        for status, host in ((500, HOST), (429, "api.example.test")):
            with (
                answer(status),
                self.assertRaises(requests.HTTPError),
                hardcover_or_skip(),
            ):
                ask(host)
