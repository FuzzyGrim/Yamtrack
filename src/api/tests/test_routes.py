import re

import yaml
from django.conf import settings
from django.test import SimpleTestCase

from api.permissions import HasScope
from api.urls import urlpatterns
from apikeys.scopes import SCOPES

# Routes anyone may call. Adding one here is a deliberate decision.
PUBLIC = {"api_health", "api_info"}
# Served only with SPECTACULAR_ENABLE_SERVE, not part of the API.
DOCS = {"api_schema", "api_docs"}
SAFE = {"get"}


def schema_path(pattern):
    """Turn a route regex into its openapi.yaml path."""
    path = pattern.removeprefix("^").removesuffix("/?$")
    path = re.sub(r"\(\?P<(\w+)>[^)]*\)", r"{\1}", path)
    return f"/api/v1/{path}/"


class RouteGuardTests(SimpleTestCase):
    """Every API route is documented and protected by a scope."""

    def routes(self):
        """Yield name, schema path, view class and its methods."""
        for url in urlpatterns:
            if url.name in DOCS:
                continue
            view = url.callback.view_class
            methods = [
                method
                for method in ("get", "post", "put", "patch", "delete")
                if hasattr(view, method)
            ]
            yield url.name, schema_path(url.pattern.regex.pattern), view, methods

    def test_every_route_is_in_openapi_yaml(self):
        """A new route needs `manage.py generate_openapi`."""
        schema = yaml.safe_load((settings.BASE_DIR.parent / "openapi.yaml").read_text())
        for name, path, _view, methods in self.routes():
            with self.subTest(route=name):
                self.assertLessEqual(set(methods), set(schema["paths"].get(path, {})))

    def test_every_route_has_a_scope(self):
        """A new view subclasses LibraryView or ListensView (api.scopes)."""
        for name, _path, view, methods in self.routes():
            if name in PUBLIC:
                continue
            with self.subTest(route=name):
                self.assertIn(HasScope, view.permission_classes)
                for method in methods:
                    attr = "read_scope" if method in SAFE else "write_scope"
                    self.assertIn(getattr(view, attr, None), SCOPES, method)
