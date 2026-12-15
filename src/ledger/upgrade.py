"""Upgrade readiness and a small status report."""

from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from ledger.models import BackupRun


def pending_migrations():
    """Return the migrations that have not been applied yet."""
    executor = MigrationExecutor(connection)
    return [
        f"{m.app_label}.{m.name}"
        for m, _ in executor.migration_plan(executor.loader.graph.leaf_nodes())
    ]


def backup_state(max_age_hours=36):
    """Return none, failed, stale or ok for the newest backup run."""
    last = BackupRun.objects.first()
    if last is None:
        return "none"
    if not last.ok:
        return "failed"
    fresh = timezone.now() - last.created_at < timedelta(hours=max_age_hours)
    return "ok" if fresh else "stale"


def integrations():
    """Return which outside services are configured (names only, no values)."""
    return {
        "navidrome": bool(
            settings.NAVIDROME_URL
            and (
                settings.NAVIDROME_API_KEY
                or (settings.NAVIDROME_USER and settings.NAVIDROME_PASSWORD)
            )
        ),
        "jellyfin": bool(settings.JELLYFIN_URL and settings.JELLYFIN_NOW_KEY),
        "lastfm": bool(settings.LASTFM_API_KEY and settings.LASTFM_USER),
        "listenbrainz": bool(settings.LISTENBRAINZ_TOKEN),
    }


def status():
    """Return the public status: version, pending migrations, backup state."""
    pending = pending_migrations()
    return {
        "version": settings.VERSION,
        "migrations_pending": len(pending),
        "backup": backup_state(),
        "integrations": integrations(),
    }
