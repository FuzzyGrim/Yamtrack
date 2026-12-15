"""Create the artists, albums and songs behind existing listens."""

from django.core.management.base import BaseCommand

from listens import entities


class Command(BaseCommand):
    """python manage.py backfill_music. Safe to repeat."""

    help = "Give every listen its song, album and artists. Safe to repeat."

    def handle(self, *_args, **_options):
        """Run the backfill and print the counts."""
        self.stdout.write(str(entities.backfill()))
