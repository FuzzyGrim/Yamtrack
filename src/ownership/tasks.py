"""Background jobs for ownership mirrors."""

from config.jobs import shared_task
from ownership import jellyfin


@shared_task(name="Mirror Jellyfin")
def mirror_jellyfin():
    """Refresh what is on the Jellyfin server."""
    return jellyfin.mirror()
