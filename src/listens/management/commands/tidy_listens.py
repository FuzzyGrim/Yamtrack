from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from listens import tidy


class Command(BaseCommand):
    """Merge double listens and credit collaborations to each artist."""

    help = "Merge listens stored twice and split joined artist credits."

    def add_arguments(self, parser):
        """Add the dry run switch."""
        parser.add_argument(
            "--dry-run", action="store_true", help="only say what would change"
        )

    def handle(self, *args, **options):  # noqa: ARG002
        """Run for every account."""
        dry = options["dry_run"]
        for user in get_user_model().objects.all():
            pairs = tidy.doubles(user)
            if not dry:
                for keep, drop in pairs:
                    tidy.merge(keep, drop)
            joined = tidy.joined_credits(user)
            if not dry:
                for track, names in joined:
                    tidy.split_credit(track, names)
            self.stdout.write(
                f"{user.username}: {len(pairs)} double listens, "
                f"{len(joined)} joined credits"
                + (" (dry run, nothing changed)" if dry else "")
            )
            for keep, drop in pairs[:10]:
                self.stdout.write(f"  {keep.artist} | {keep.track} <- {drop.artist}")
