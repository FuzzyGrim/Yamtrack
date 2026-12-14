"""Repair data left by old imports and old status rules.

Dry run by default; pass --apply to change anything. Safe to repeat.
"""

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from app.models import NO_END_STATUSES, Game, MediaTypes, Status
from ledger.models import Experience, Opinion, Progress
from ownership.models import Entitlement

# Never a status of the game list: owning is library, intending is a plan.
NOT_LIST_STATUSES = (
    Status.OWNED.value,
    Status.BACKLOG.value,
    Status.WISHLIST.value,
    Status.AVAILABLE.value,
)


def _media_models():
    """Return every tracked media model that has an end date field."""
    found = []
    for media_type in MediaTypes.values:
        model = apps.get_model("app", media_type.replace("_", "").capitalize())
        names = {f.name for f in model._meta.get_fields()}
        if "end_date" in names and "status" in names:
            found.append(model)
    return found


def never_played_game_ids():
    """Return ids of list rows that are only ownership: no play, no choice made."""
    owned_items = set(
        Entitlement.objects.exclude(work__item=None).values_list(
            "work__item_id", flat=True
        )
    )
    return [
        game.id
        for game in Game.objects.filter(progress=0).only("id", "status", "item_id")
        if game.status in NOT_LIST_STATUSES
        or (game.status == Status.PLANNING.value and game.item_id in owned_items)
    ]


def stale_end_dates():
    """Return {model: queryset} of rows with an end date their status cannot have."""
    return {
        model: model.objects.filter(status__in=NO_END_STATUSES, end_date__isnull=False)
        for model in _media_models()
    }


class Command(BaseCommand):
    """Report and repair library data."""

    help = "Remove store-import rows from the game list, clear stale end dates."

    def add_arguments(self, parser):
        """Add the --apply flag."""
        parser.add_argument("--apply", action="store_true", help="make the changes")

    def handle(self, *args, **options):  # noqa: ARG002
        """Count what is wrong; fix it when asked."""
        apply = options["apply"]
        game_ids = never_played_game_ids()
        stale = {m: qs.count() for m, qs in stale_end_dates().items()}
        orphans = {
            "opinion": Opinion.objects.filter(work__isnull=True).count(),
            "experience": Experience.objects.filter(work__isnull=True).count(),
        }
        self.stdout.write(f"game list rows that are only ownership: {len(game_ids)}")
        for model, count in stale.items():
            self.stdout.write(f"stale end dates on {model.__name__}: {count}")
        self.stdout.write(f"rows with no work: {orphans}")
        if not apply:
            self.stdout.write("dry run; nothing changed (use --apply)")
            return
        with transaction.atomic():
            games = Game.objects.filter(id__in=game_ids).select_related("item")
            work_ids = [g.item.work.id for g in games if hasattr(g.item, "work")]
            Progress.objects.filter(
                work_id__in=work_ids,
                status__in=[*NOT_LIST_STATUSES, Status.PLANNING.value],
            ).delete()
            games.delete()
            for qs in stale_end_dates().values():
                qs.update(end_date=None)
            Opinion.objects.filter(work__isnull=True).delete()
            Experience.objects.filter(work__isnull=True).delete()
        self.stdout.write("repaired")
