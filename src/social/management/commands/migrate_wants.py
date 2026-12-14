"""Move Planning, Backlog and Wishlist list rows to wants (dry run by default)."""

from django.core.management.base import BaseCommand

from social import wants


class Command(BaseCommand):
    """Convert list rows that are really wants."""

    help = "Planning, Backlog and Wishlist list rows become wants; safe to repeat."

    def add_arguments(self, parser):
        """Add the --apply flag."""
        parser.add_argument("--apply", action="store_true", help="make the changes")

    def handle(self, *args, **options):  # noqa: ARG002
        """Count, and convert when asked."""
        counts = wants.convert_legacy(apply=options["apply"])
        self.stdout.write(f"rows that are wants: {counts}")
        if not options["apply"]:
            self.stdout.write("dry run; nothing changed (use --apply)")
