"""Fill the systems of IGDB games from IGDB (Windows, Linux, consoles ...)."""

from django.core.management.base import BaseCommand

from app import platforms
from app.models import Item, MediaTypes, Sources
from app.providers import igdb


class Command(BaseCommand):
    """Fetch platforms for games that have none yet."""

    help = "Fetch which systems each IGDB game runs on."

    def handle(self, *args, **options):  # noqa: ARG002
        """Look up every IGDB game without systems."""
        done = 0
        todo = Item.objects.filter(
            media_type=MediaTypes.GAME.value, source=Sources.IGDB.value, oses=""
        )
        for item in todo:
            try:
                meta = igdb.game(item.media_id)
            except Exception as error:  # noqa: BLE001
                self.stderr.write(f"{item.title}: {error}")
                continue
            keys = platforms.buckets(meta.get("details", {}).get("platforms") or [])
            if keys:
                item.oses = platforms.pack(keys)
                item.save(update_fields=["oses"])
                done += 1
        self.stdout.write(f"{done} of {todo.count()} games got their systems")
