"""Restore a user's data from a backup zip."""

from django.core.management.base import BaseCommand

from ledger import backup


class Command(BaseCommand):
    """Import one user's export from a backup (repeat-safe)."""

    help = "Restore a user's ledger data from a backup zip."

    def add_arguments(self, parser):
        """Add options."""
        parser.add_argument("zipfile")
        parser.add_argument("username")

    def handle(self, *args, **options):  # noqa: ARG002
        """Run and print counts."""
        self.stdout.write(
            str(backup.restore_user_export(options["zipfile"], options["username"]))
        )
