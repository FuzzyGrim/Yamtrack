from django.core.management.base import BaseCommand

from app.providers import services
from catalog import credits as credit_rows
from catalog.models import Work


class Command(BaseCommand):
    """Fill creator pages from what the providers already know."""

    help = "Record directors, studios and authors of works with a provider item."

    def add_arguments(self, parser):
        """Limit how many providers are asked."""
        parser.add_argument("--limit", type=int, default=500)

    def handle(self, *args, **options):  # noqa: ARG002
        """Ask for works that have no credit yet."""
        works = (
            Work.objects.filter(item__isnull=False, credits=None)
            .exclude(item__source="manual")
            .exclude(item__media_type__in=["season", "episode"])
            .select_related("item")
        )
        done = 0
        for work in works[: options["limit"]]:
            item = work.item
            try:
                data = services.get_media_metadata(
                    item.media_type, item.media_id, item.source
                )
            except services.ProviderAPIError as error:
                self.stderr.write(f"{work.title}: {error}")
                continue
            credit_rows.record(work, data.get("details"))
            done += 1
        self.stdout.write(f"Asked about {done} works.")
