"""Fill the format (show, movie, OVA, special) of anime from MyAnimeList."""

from django.core.management.base import BaseCommand

from app import anime_format


class Command(BaseCommand):
    """Fetch the format of every anime item that has none yet."""

    help = "Store each anime's MAL format so the list can split shows from films."

    def handle(self, *args, **options):  # noqa: ARG002
        """Run the filler once."""
        self.stdout.write(f"{anime_format.fill()} anime got their format")
