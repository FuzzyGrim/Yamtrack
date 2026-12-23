from django.core.management.base import BaseCommand

from config import diagnostics


class Command(BaseCommand):
    """Print the problem report, for when the pages that show it are broken."""

    help = "Print the problem report: errors with every personal value removed."

    def handle(self, *_args, **_options):
        """Write the report to standard output."""
        self.stdout.write(diagnostics.report(), ending="")
