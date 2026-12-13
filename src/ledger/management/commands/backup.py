"""Write a backup zip."""

from django.core.management.base import BaseCommand

from ledger import backup


class Command(BaseCommand):
    """Create a backup now."""

    help = "Write a backup zip (per-user exports plus the SQLite file)."

    def add_arguments(self, parser):
        """Add options."""
        parser.add_argument("--dir", default=None)

    def handle(self, *args, **options):  # noqa: ARG002
        """Run and print the file name."""
        self.stdout.write(str(backup.make_backup(options["dir"])))
