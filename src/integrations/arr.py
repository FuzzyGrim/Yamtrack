"""Read Radarr and Sonarr, and ask Seerr for a title. Nothing is edited there."""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
TIMEOUT = 8


def _get(base, key, path, **params):
    response = requests.get(
        f"{base.rstrip('/')}{path}",
        params=params,
        headers={"X-Api-Key": key},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def configured(media_type):
    """Say whether there is anything to ask about this type."""
    if media_type == "movie":
        return bool(settings.RADARR_URL or settings.SEERR_URL)
    return bool(settings.SONARR_URL or settings.SEERR_URL)


def _movie(tmdb_id):
    base, key = settings.RADARR_URL, settings.RADARR_API_KEY
    found = _get(base, key, "/api/v3/movie", tmdbId=tmdb_id)
    if found and found[0].get("hasFile"):
        return "on the server"
    if found and _get(base, key, "/api/v3/queue/details", movieId=found[0]["id"]):
        return "downloading"
    return "monitored" if found and found[0].get("monitored") else "missing"


def _show(tvdb_id):
    found = _get(
        settings.SONARR_URL,
        settings.SONARR_API_KEY,
        "/api/v3/series",
        tvdbId=tvdb_id,
    )
    if not found:
        return "missing"
    stats = found[0].get("statistics") or {}
    have, total = stats.get("episodeFileCount", 0), stats.get("episodeCount", 0)
    if have:
        return f"on the server, {have} of {total} episodes"
    return "monitored" if found[0].get("monitored") else "missing"


def state(media_type, tmdb_id, tvdb_id=""):
    """Return "on the server", "downloading", "monitored", "missing" or ""."""
    try:
        if media_type == "movie" and settings.RADARR_URL:
            return _movie(tmdb_id)
        if media_type == "tv" and settings.SONARR_URL and tvdb_id:
            return _show(tvdb_id)
    except (requests.RequestException, ValueError, KeyError) as error:
        logger.warning("Arr status failed: %s", type(error).__name__)
    return ""


def ask(media_type, tmdb_id):
    """Send one request to Seerr; return True when it accepted it."""
    body = {"mediaType": media_type, "mediaId": int(tmdb_id)}
    if media_type == "tv":
        body["seasons"] = "all"
    try:
        response = requests.post(
            f"{settings.SEERR_URL.rstrip('/')}/api/v1/request",
            json=body,
            headers={"X-Api-Key": settings.SEERR_API_KEY},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        logger.warning("Seerr request failed: %s", type(error).__name__)
        return False
    return True
