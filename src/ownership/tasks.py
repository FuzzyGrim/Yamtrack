"""Background jobs for ownership mirrors."""

from config.jobs import shared_task
from ownership import jellyfin, navidrome


@shared_task(name="Mirror Jellyfin")
def mirror_jellyfin():
    """Refresh what is on the Jellyfin server."""
    return jellyfin.mirror()


@shared_task(name="Mirror Navidrome")
def mirror_navidrome():
    """Refresh which albums are on the Navidrome server."""
    return navidrome.mirror()
