"""Provider API keys from the environment, the admin panel and later sources.

Precedence: environment (NAME or NAME_FILE), then each entry of SOURCES in
order, then the built-in default from settings. Values from SOURCES are written
onto django.conf.settings at the start of every request and background job, so
a change needs no restart.

A source (the panel, the UnENVerse vault) is any object with a `label` and a
`values()` method returning {setting name: plain value}; SOURCES is in
precedence order.
"""

import logging
import threading

from cryptography.fernet import InvalidToken
from decouple import config
from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

from integrations.imports.helpers import decrypt, encrypt
from integrations.models import ProviderKey
from integrations.unv import UnvSource

logger = logging.getLogger(__name__)

KEYS = {
    "TMDB_API": "TMDB API key",
    "TVDB_API": "TVDB API key",
    "MAL_API": "MyAnimeList client ID",
    "IGDB_ID": "IGDB client ID",
    "IGDB_SECRET": "IGDB client secret",
    "BGG_API_TOKEN": "BoardGameGeek token",
    "HARDCOVER_API": "Hardcover API key",
    "COMICVINE_API": "ComicVine API key",
    "STEAM_API_KEY": "Steam Web API key",
    "STEAMGRIDDB_API_KEY": "SteamGridDB API key",
    "TRAKT_API": "Trakt client ID",
    "TRAKT_API_SECRET": "Trakt client secret",
    "ANILIST_ID": "AniList client ID",
    "ANILIST_SECRET": "AniList client secret",
    "SIMKL_ID": "Simkl client ID",
    "SIMKL_SECRET": "Simkl client secret",
    "LASTFM_API_KEY": "Last.fm API key",
    "LASTFM_SECRET": "Last.fm shared secret",
    "LASTFM_SESSION_KEY": "Last.fm session key (made by Connect Last.fm)",
    "LISTENBRAINZ_TOKEN": "ListenBrainz token",
    "NAVIDROME_API_KEY": "Navidrome API key",
    "NAVIDROME_PASSWORD": "Navidrome password",
    "JELLYFIN_API_KEY": "Jellyfin API key",
    "JELLYFIN_NOW_KEY": "Jellyfin now-playing key",
    "PLEX_TOKEN": "Plex token",
    "EMBY_API_KEY": "Emby API key",
    "AUDIOBOOKSHELF_TOKEN": "Audiobookshelf token",
    "KOMGA_API_KEY": "Komga API key",
    "OMDB_API_KEY": "OMDb API key",
}

# Login tokens the providers cache; they belong to the key that fetched them.
TOKEN_CACHE_KEYS = ("igdb_access_token", "tvdb_access_token")


class PanelSource:
    """Keys saved in the admin panel, encrypted in the database."""

    label = _("panel")

    def values(self):
        """Return the stored keys that can still be decrypted."""
        found = {}
        for row in ProviderKey.objects.all():
            try:
                found[row.name] = decrypt(row.value)
            except InvalidToken:
                logger.warning("%s was saved under another SECRET; set it again", row)
        return found


SOURCES = [PanelSource(), UnvSource()]

_originals = {}  # setting name -> value it had before a source overrode it
_lock = threading.Lock()


def from_environment(name):
    """Return whether NAME or NAME_FILE is set outside the application."""
    return bool(config(name, default="") or config(f"{name}_FILE", default=""))


def _resolve():
    """Return {name: (value, source label)} for keys a source overrides."""
    found = {}
    for source in reversed(SOURCES):
        for name, value in source.values().items():
            if name in KEYS and value and not from_environment(name):
                found[name] = (value, source.label)
    return found


def apply():
    """Put source values onto settings and undo the ones that were removed."""
    # Resolved before the lock: a slow vault must not queue every request.
    found = _resolve()
    with _lock:
        changed = False
        for name in [n for n in _originals if n not in found]:
            setattr(settings, name, _originals.pop(name))
            changed = True
        for name, (value, _label) in found.items():
            _originals.setdefault(name, getattr(settings, name))
            if getattr(settings, name) != value:
                setattr(settings, name, value)
                changed = True
        if changed:
            cache.delete_many(TOKEN_CACHE_KEYS)


def status():
    """Return one row per key for the panel. Never includes a value."""
    found = _resolve()
    rows = []
    for name, title in KEYS.items():
        env = from_environment(name)
        if env:
            source = _("environment")
        elif name in found:
            source = found[name][1]
        else:
            source = _("built-in default")
        is_set = bool(env or name in found or getattr(settings, name))
        rows.append(
            {
                "name": name,
                "title": title,
                "is_set": is_set,
                "source": source if is_set else "",
                "locked": env,
                "saved": ProviderKey.objects.filter(name=name).exists(),
            }
        )
    return rows


def save(name, value):
    """Store a panel key encrypted."""
    if name == "HARDCOVER_API" and not value.startswith("Bearer "):
        value = f"Bearer {value}"
    ProviderKey.objects.update_or_create(name=name, defaults={"value": encrypt(value)})


def remove(name):
    """Delete a panel key."""
    ProviderKey.objects.filter(name=name).delete()


class ProviderKeysMiddleware:
    """Refresh provider keys before each request."""

    def __init__(self, get_response):
        """Keep the next handler."""
        self.get_response = get_response

    def __call__(self, request):
        """Apply the current keys, then continue."""
        apply()
        return self.get_response(request)
