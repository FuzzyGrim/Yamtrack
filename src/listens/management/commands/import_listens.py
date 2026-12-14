"""Import a listening history file for a user."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from listens import koito
from listens.importers import import_file, import_koito
from users.models import User


class Command(BaseCommand):
    """python manage.py import_listens USERNAME FILE."""

    help = (
        "Import ListenBrainz, Spotify, Last.fm or Koito (koito.db) history. "
        "Safe to repeat."
    )

    def add_arguments(self, parser):
        """Take a username and a file."""
        parser.add_argument("username")
        parser.add_argument("path")

    def handle(self, *_args, **options):
        """Run the import and print the counts."""
        user = User.objects.filter(username=options["username"]).first()
        path = Path(options["path"])
        if user is None or not path.is_file():
            msg = "Unknown user or file"
            raise CommandError(msg)
        with path.open("rb") as handle:
            is_koito = handle.read(16) == koito.SQLITE_MAGIC
        if is_koito:
            counts = import_koito(user, koito.read_path(path))
        else:
            counts = import_file(user, path.name, path.read_bytes())
        self.stdout.write(str(counts))
