"""Link DLC-like library entries to their base game (dry run by default)."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from ownership import addons


class Command(BaseCommand):
    """Find add-ons in the library and mark them as add-ons of a base game."""

    help = "Library entries that read like DLC become add-ons of the base game."

    def add_arguments(self, parser):
        """Add --apply."""
        parser.add_argument("--apply", action="store_true", help="make the changes")

    def handle(self, *args, **options):  # noqa: ARG002
        """Report per user, and link when asked."""
        for user in get_user_model().objects.all():
            linked, unmatched = addons.link(
                addons.user_works(user), apply=options["apply"]
            )
            self.stdout.write(
                f"{user.username}: {len(linked)} add-ons matched, "
                f"{len(unmatched)} with no base game"
            )
            for title, parent in linked[:20]:
                self.stdout.write(f"  {title} -> {parent}")
            for title in unmatched[:20]:
                self.stdout.write(f"  unmatched: {title}")
