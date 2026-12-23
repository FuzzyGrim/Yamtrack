"""Load a franchise tree from an outline file (see relations/outline.py)."""

from pathlib import Path

from django.core.management.base import BaseCommand

from relations import outline


class Command(BaseCommand):
    """Create franchises and their works from a markdown outline."""

    help = "Load a nested franchise outline: headings nest, bullets are works."

    def add_arguments(self, parser):
        """Add the file and an optional root name."""
        parser.add_argument("path")
        parser.add_argument("--root", default="")

    def handle(self, *args, **options):  # noqa: ARG002
        """Run the loader and print the counts."""
        text = Path(options["path"]).read_text(encoding="utf-8")
        nodes, works, stubs = outline.load(text, options["root"])
        self.stdout.write(
            f"{nodes} franchises, {works} memberships, {stubs} stub works"
        )
