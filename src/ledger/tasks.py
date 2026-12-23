"""Background jobs for the ledger."""

from django.conf import settings

from config.jobs import shared_task
from ledger import policy


@shared_task(name="Backup")
def run_backup():
    """Write a backup when a backup directory is configured."""
    if not (settings.ML_BACKUP_DIR or settings.ML_BACKUP_POLICY):
        return None
    return [r.path or r.detail for r in policy.run_due()]


@shared_task(name="Catch-up digest")
def catch_up_digest():
    """Send the catch-up list to users whose chosen weekday is today."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415
    from django.utils import timezone  # noqa: PLC0415

    from ledger import insight  # noqa: PLC0415

    users = get_user_model().objects.filter(
        catch_up_enabled=True,
        catch_up_weekday=timezone.localdate().weekday(),
        is_active=True,
    )
    return insight.send_catch_up_digest(users.exclude(notification_urls=""))


@shared_task(name="Sync ledger")
def sync_ledger():
    """Copy Yamtrack rows into the catalog and ledger (idempotent)."""
    from ledger import backfill  # noqa: PLC0415

    return backfill.run()


@shared_task(name="Compare ledger")
def compare_ledger():
    """Compare Yamtrack and ledger counts and log any mismatch."""
    import logging  # noqa: PLC0415

    from ledger import compare  # noqa: PLC0415

    result = compare.compare()
    if result["mismatches"]:
        logging.getLogger(__name__).warning("Ledger mismatch: %s", result["mismatches"])
    return result
