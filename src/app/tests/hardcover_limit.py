"""Tests that call Hardcover live step aside when it refuses the shared key."""

from contextlib import contextmanager
from unittest import SkipTest
from unittest.mock import patch
from urllib.parse import urlsplit

import requests

HOST = "api.hardcover.app"


@contextmanager
def hardcover_or_skip():
    """Skip the test if Hardcover answered "too many requests" inside the block.

    Importers swallow that answer and simply come back short, so it is read off
    the wire. Any other failure still fails. Works as a decorator too.
    """
    refused = []
    send = requests.Session.send

    def watch(session, request, **options):
        response = send(session, request, **options)
        too_many = response.status_code == requests.codes.too_many_requests
        if too_many and urlsplit(request.url).hostname == HOST:
            refused.append(request.url)
        return response

    with patch.object(requests.Session, "send", watch):
        try:
            yield
        finally:
            if refused:
                msg = "Hardcover refused the request: too many requests"
                raise SkipTest(msg)
