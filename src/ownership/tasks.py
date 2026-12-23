"""Background jobs for ownership mirrors."""

from config.jobs import shared_task
from ownership import jellyfin, mirrors, navidrome


@shared_task(name="Mirror Jellyfin")
def mirror_jellyfin():
    """Refresh what is on the Jellyfin server."""
    return jellyfin.mirror()


@shared_task(name="Mirror Navidrome")
def mirror_navidrome():
    """Refresh which albums are on the Navidrome server."""
    return navidrome.mirror()


@shared_task(name="Mirror Plex")
def mirror_plex():
    """Refresh what is on the Plex server."""
    return mirrors.mirror_plex()


@shared_task(name="Mirror Emby")
def mirror_emby():
    """Refresh what is on the Emby server."""
    return mirrors.mirror_emby()


@shared_task(name="Mirror Audiobookshelf")
def mirror_audiobookshelf():
    """Refresh which audiobooks are on the Audiobookshelf server."""
    return mirrors.mirror_audiobookshelf()


@shared_task(name="Mirror Komga")
def mirror_komga():
    """Refresh which series are on the Komga server."""
    return mirrors.mirror_komga()


TASKS = {
    "jellyfin": mirror_jellyfin,
    "plex": mirror_plex,
    "emby": mirror_emby,
    "audiobookshelf": mirror_audiobookshelf,
    "navidrome": mirror_navidrome,
    "komga": mirror_komga,
}
