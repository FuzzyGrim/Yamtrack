"""Copy Yamtrack data into the catalog and ledger."""

from django.core.management.base import BaseCommand

from ledger import backfill


class Command(BaseCommand):
    """Run the Yamtrack to ledger backfill."""

    help = "Copy Yamtrack items and personal rows into catalog and ledger (idempotent)."

    def handle(self, *args, **options):  # noqa: ARG002
        """Run and print counts."""
        self.stdout.write(str(backfill.run()))
