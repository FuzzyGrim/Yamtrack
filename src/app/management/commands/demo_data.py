"""Fill a new account with sample entries, to look around or take screenshots."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from app.models import Book, Game, Item, MediaTypes, Movie, Sources, Status
from listens import ingest

SAMPLES = (
    (Movie, MediaTypes.MOVIE, "The Paper Lantern", 1),
    (Movie, MediaTypes.MOVIE, "North of the River", 1),
    (Game, MediaTypes.GAME, "Orbit Gardener", 540),
    (Game, MediaTypes.GAME, "Salt and Signal", 90),
    (Book, MediaTypes.BOOK, "A Quiet Ledger", 210),
)
SONGS = (("Mira Vale", "Low Tide"), ("Mira Vale", "Lamp"), ("The Ferries", "Harbor"))
PLAYS = 30


class Command(BaseCommand):
    """Create a demo account with made-up titles and listens."""

    help = "Create a new user with sample data (never touches an existing account)."

    def add_arguments(self, parser):
        """Add options."""
        parser.add_argument("username")
        parser.add_argument("password")

    def handle(self, *args, **options):  # noqa: ARG002
        """Create the account and its entries."""
        users = get_user_model().objects
        if users.filter(username=options["username"]).exists():
            msg = "That account exists; pick a new name."
            raise CommandError(msg)
        user = users.create_user(options["username"], password=options["password"])
        now = timezone.now()
        for number, (model, media_type, title, progress) in enumerate(SAMPLES):
            item, _ = Item.objects.get_or_create(
                media_id=f"demo-{number}",
                source=Sources.MANUAL.value,
                media_type=media_type.value,
                defaults={"title": title, "image": "none"},
            )
            model.objects.create(
                user=user,
                item=item,
                status=Status.COMPLETED.value if number % 2 else Status.PLANNING.value,
                progress=progress if number % 2 else 0,
            )
        for number in range(PLAYS):
            artist, track = SONGS[number % len(SONGS)]
            ingest.record(
                user,
                "manual",
                f"demo-{number}",
                now - timedelta(hours=number * 5),
                artist,
                track,
            )
        self.stdout.write(f"Made {len(SAMPLES)} entries and {PLAYS} listens.")
