"""Every route in Koito's engine/routes.go resolves to a view taking its method."""

from django.urls import resolve

from webapi.serializers import image_uuid
from webapi.tests.support import BASE, WebApiCase

LBZ = "/apis/listenbrainz/1/"


def _entity(kind, *routes):
    """Return (method, path) pairs under one entity."""
    return [(method, f"{kind}/1{suffix}") for method, suffix in routes]


COMMON = (
    ("GET", ""),
    ("GET", "/aliases"),
    ("GET", "/interest"),
    ("DELETE", ""),
    ("DELETE", "/aliases"),
    ("POST", "/merge"),
    ("POST", "/aliases"),
    ("PATCH", ""),
    ("PATCH", "/aliases/primary"),
)
WEB = [
    *_entity("artist", *COMMON, ("PATCH", "/image")),
    *_entity(
        "album",
        *COMMON,
        ("PATCH", "/image"),
        ("GET", "/artists"),
        ("PATCH", "/artists/1"),
    ),
    *_entity(
        "track",
        *COMMON,
        ("GET", "/artists"),
        ("POST", "/artists"),
        ("PATCH", "/artists/1"),
        ("DELETE", "/artists/1"),
    ),
    *(
        ("GET", name)
        for name in (
            "config",
            "health",
            "top/tracks",
            "top/albums",
            "top/artists",
            "listens",
            "listen-activity",
            "first-activity",
            "now-playing",
            "stats",
            "search",
            "summary",
            "export",
            "user",
            "user/apikeys",
        )
    ),
    ("POST", "logout"),
    ("POST", "login"),
    ("POST", "listens"),
    ("DELETE", "listens"),
    ("POST", "user/apikeys"),
    ("PATCH", "user/apikeys/1"),
    ("DELETE", "user/apikeys/1"),
    ("PATCH", "user"),
    ("DELETE", "data"),
]
ROUTES = [
    *((method, BASE + path) for method, path in WEB),
    ("POST", LBZ + "submit-listens"),
    ("GET", LBZ + "validate-token"),
    ("GET", f"/image/{image_uuid('albums', 1)}/small.webp"),
]


class RouteTests(WebApiCase):
    """Nothing Koito calls is missing."""

    def test_every_koito_route_takes_its_method(self):
        """Each path reaches one of our views, which does not answer 405."""
        for method, path in ROUTES:
            with self.subTest(method=method, path=path):
                module = resolve(path).func.__module__
                self.assertRegex(module, r"^(webapi|apikeys|listens)\.")
                self.client.force_login(self.ana)
                response = self.client.generic(method, path)
                self.assertNotEqual(response.status_code, 405)
