"""Kodi scrobbles, sent in the Jellyfin webhook shape (for example by an add-on)."""

from .jellyfin import JellyfinWebhookProcessor

ID_NAMES = {"tmdb": "Tmdb", "imdb": "Imdb", "tvdb": "Tvdb"}


def _fix_ids(part):
    ids = part.get("ProviderIds") or {}
    part["ProviderIds"] = {ID_NAMES.get(k.lower(), k): str(v) for k, v in ids.items()}


class KodiWebhookProcessor(JellyfinWebhookProcessor):
    """Kodi writes the id names in lower case and ids as numbers."""

    def process_payload(self, payload, user):
        """Accept Play and Stop in Jellyfin's shape."""
        item = payload.setdefault("Item", {})
        item.setdefault("UserData", {"Played": False})
        _fix_ids(item)
        _fix_ids(payload.setdefault("Series", {}))
        super().process_payload(payload, user)
