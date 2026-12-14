"""Measure the ledger against a synthetic library (rolled back afterwards)."""

import json
import resource
import time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog.models import Kind, Work
from ledger import plans, vault
from ledger.jsonl_export import export_jsonl
from ledger.models import Progress

TARGETS = {"select_s": 2.0, "jsonl_export_s": 15.0, "vault_export_s": 30.0}


class Command(BaseCommand):
    """Time the main reads on N works and fail when a target is missed."""

    help = "Benchmark the ledger on a synthetic library; nothing is kept."

    def add_arguments(self, parser):
        """Add the size option."""
        parser.add_argument("--items", type=int, default=20000)

    def _time(self, fn):
        start = time.monotonic()
        fn()
        return round(time.monotonic() - start, 3)

    def handle(self, *args, **options):  # noqa: ARG002
        """Build the library inside a transaction, time it, roll it back."""
        n = options["items"]
        result = {"items": n}
        with transaction.atomic():
            user = get_user_model().objects.create_user("bench-user")
            works = Work.objects.bulk_create(
                Work(kind=Kind.GAME, title=f"Bench {i}") for i in range(n)
            )
            Progress.objects.bulk_create(
                Progress(user=user, work=w, status="Backlog") for w in works
            )
            result["select_s"] = self._time(lambda: plans.select(user, "kind=game"))
            result["jsonl_export_s"] = self._time(lambda: list(export_jsonl(user)))
            result["vault_export_s"] = self._time(lambda: vault.export_vault(user))
            transaction.set_rollback(True)
        result["peak_rss_mb"] = round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        )
        missed = [k for k, limit in TARGETS.items() if result[k] > limit]
        result["missed"] = missed
        self.stdout.write(json.dumps(result))
        if missed:
            msg = f"Targets missed: {', '.join(missed)}"
            raise CommandError(msg, returncode=1)
