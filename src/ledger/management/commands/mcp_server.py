"""Run the MCP server on stdin and stdout for one local user."""

import os
import sys

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apikeys import access
from ledger import mcp_rpc


class Command(BaseCommand):
    """Serve MCP over stdio. Start it from an MCP client, as a local subprocess."""

    help = "MCP server over stdio (reads are free, writes need approve=true)."

    def add_arguments(self, parser):
        """Add the user option."""
        parser.add_argument("--user", required=True)

    def handle(self, *args, **options):  # noqa: ARG002
        """Serve until stdin closes."""
        user = get_user_model().objects.filter(username=options["user"]).first()
        if user is None:
            msg = "User not found"
            raise CommandError(msg, returncode=3)

        def out(text):
            sys.stdout.write(text + "\n")
            sys.stdout.flush()

        try:
            key = access.resolve(user, os.environ.get(access.TOKEN_ENV))
        except access.AccessError as e:
            raise CommandError(str(e), returncode=5) from e
        mcp_rpc.serve(user, sys.stdin, out, key)
