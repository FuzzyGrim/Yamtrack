"""ML_TOKEN scopes and the ml and MCP audit log."""

import os
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apikeys.models import AccessLog, ApiKey
from ledger import mcp_rpc
from users.models import User


class AccessTests(TestCase):
    """A key limits what a local call may do, and every call is logged."""

    def setUp(self):
        """Create a user and a read-only key."""
        self.user = User.objects.create_user(username="joy", password="x")  # noqa: S106
        self.key, self.token = ApiKey.issue(self.user, "ro", ["library:read"])

    def ml(self, token, *args):
        """Run ml with a token in the environment."""
        with mock.patch.dict(os.environ, {"ML_TOKEN": token}):
            call_command("ml", *args, "--user", "joy", stdout=StringIO())

    def test_ml_scopes_and_log(self):
        """Reading passes, writing and bad tokens are denied."""
        self.ml(self.token, "ls")
        for token, args in (
            (self.token, ("edit", "--set", "status=Backlog")),
            ("mlk_bad_token", ("ls",)),
        ):
            with self.assertRaises(CommandError) as ctx:
                self.ml(token, *args)
            self.assertEqual(ctx.exception.returncode, 5)
        self.assertEqual(
            list(AccessLog.objects.order_by("id").values_list("ok", flat=True)),
            [True, False, False],
        )

    def test_mcp_scopes_and_revocation(self):
        """A write tool is refused, and so is everything after revocation."""

        def call(name, args):
            message = {"id": 1, "method": "tools/call"}
            message["params"] = {"name": name, "arguments": args}
            return mcp_rpc.handle(self.user, message, self.key)["result"]

        self.assertNotIn("isError", call("library_search", {"selector": ""}))
        self.assertTrue(call("plan_create", {"selector": "", "set": []})["isError"])
        ApiKey.objects.filter(pk=self.key.pk).update(revoked_at="2000-01-01T00:00Z")
        self.assertTrue(call("library_search", {"selector": ""})["isError"])
        self.assertEqual(AccessLog.objects.filter(surface="mcp", ok=False).count(), 2)
