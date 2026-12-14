"""Check that an upgrade is safe: fresh backup, pending migrations."""

import json

from django.core.management.base import BaseCommand, CommandError

from ledger import policy, upgrade


class Command(BaseCommand):
    """Print the upgrade report; --backup makes a fresh backup first."""

    help = "Report pending migrations and backup freshness before an upgrade."

    def add_arguments(self, parser):
        """Add the backup option."""
        parser.add_argument("--backup", action="store_true")

    def handle(self, *args, **options):  # noqa: ARG002
        """Print JSON and fail when migrations are pending without a fresh backup."""
        if options["backup"]:
            for job in policy.load_jobs():
                policy.run_job(job)
        report = upgrade.status()
        report["pending"] = upgrade.pending_migrations()
        self.stdout.write(json.dumps(report))
        if report["pending"] and report["backup"] != "ok":
            msg = "Migrations are pending and there is no fresh good backup"
            raise CommandError(msg, returncode=1)
