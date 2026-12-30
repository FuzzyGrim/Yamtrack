"""Replay stored provider responses so tests never reach the network.

Every outgoing `requests` and `aiohttp` call is answered from the JSON files in
`FIXTURES_DIR`. A request without a stored response fails the test.
"""

import hashlib
import json
import re
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qsl, unquote_plus, urlencode, urlsplit, urlunsplit

import aiohttp
import requests
from django.utils.text import slugify
from requests_ratelimiter import LimiterSession

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "app/tests/mock_data/http"

# credentials are left out of what identifies a request, and so of the fixtures
SECRET_PARAMS = {"api_key", "client_id", "client_secret", "apikey"}

MAX_SLUG_LENGTH = 60

# for the tests that run their own local server
real_send = requests.Session.send


class UnmockedRequestError(AssertionError):
    """Raised when a test makes a request that has no stored response."""


def remove_credentials(body):
    """Return a request body without its credentials."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        # not every provider takes JSON, IGDB has its own query language
        return body.decode() if isinstance(body, bytes) else body
    if isinstance(data, dict):
        data = {key: data[key] for key in data if key.lower() not in SECRET_PARAMS}
    return json.dumps(data, sort_keys=True)


def describe_request(method, url, body=None):
    """Return what identifies a request, without its credentials."""
    parts = urlsplit(str(url))
    params = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in SECRET_PARAMS
    ]
    if body:
        body = remove_credentials(body)
    return {
        "method": method.upper(),
        "url": urlunsplit(parts._replace(query=urlencode(sorted(params)))),
        "body": body or None,
    }


def get_request_slug(request):
    """Return a readable summary of a request, to tell the fixtures apart."""
    parts = urlsplit(request["url"])
    words = [parts.path, unquote_plus(parts.query)]
    try:
        body = json.loads(request["body"] or "{}")
    except json.JSONDecodeError:
        body = {}
    # GraphQL requests share their URL, only the variables are different
    variables = body.get("variables", body)
    words.extend(f"{key} {value}" for key, value in variables.items())
    slug = slugify(re.sub(r"[^\w-]+", " ", " ".join(words)))
    return slug[:MAX_SLUG_LENGTH].strip("-")


def get_fixture_path(request):
    """Return the file holding the stored response of a request."""
    host = urlsplit(request["url"]).netloc
    digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    return FIXTURES_DIR / host / f"{get_request_slug(request)}-{digest[:10]}.json"


def load_fixture(request):
    """Return the stored response of a request."""
    path = get_fixture_path(request)
    if not path.exists():
        msg = (
            f"No stored response for {request['method']} {request['url']} "
            f"(body: {request['body']}). Mock the call or add {path}"
        )
        raise UnmockedRequestError(msg)
    return json.loads(path.read_text(encoding="utf-8"))


def get_fixture_text(fixture):
    """Return the stored body as the text the provider sent."""
    body = fixture["body"]
    return body if isinstance(body, str) else json.dumps(body)


def send(_session, prepared_request, **_kwargs):
    """Answer a `requests` call with its stored response."""
    fixture = load_fixture(
        describe_request(
            prepared_request.method,
            prepared_request.url,
            prepared_request.body,
        ),
    )
    response = requests.Response()
    response.request = prepared_request
    response.url = prepared_request.url
    response.status_code = fixture["status"]
    response.reason = HTTPStatus(fixture["status"]).phrase
    response.encoding = "utf-8"
    response._content = get_fixture_text(fixture).encode()
    return response


class MockAiohttpResponse:
    """The parts of an `aiohttp` response that the providers use."""

    def __init__(self, fixture):
        """Store the response data."""
        self.status = fixture["status"]
        self._text = get_fixture_text(fixture)

    async def __aenter__(self):
        """Return the response, there is no connection to open."""
        return self

    async def __aexit__(self, *_args):
        """Do nothing, there is no connection to close."""

    async def json(self, **_kwargs):
        """Return the decoded body."""
        return json.loads(self._text)


async def aiohttp_request(_session, method, url, **_kwargs):
    """Answer an `aiohttp` call with its stored response."""
    return MockAiohttpResponse(load_fixture(describe_request(method, url)))


def install():
    """Answer every outgoing request with its stored response."""
    # LimiterSession has its own send, which would also wait for the rate limit
    requests.Session.send = send
    LimiterSession.send = send
    aiohttp.ClientSession._request = aiohttp_request
