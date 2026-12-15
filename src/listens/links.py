"""Outbound links for an artist, album or song: search pages, no network calls."""

from urllib.parse import quote_plus

from django.conf import settings

MB = "https://musicbrainz.org"


def _lastfm(artist, title, kind):
    base = "https://www.last.fm/music/"
    if kind == "artist":
        return base + quote_plus(artist)
    if kind == "album":
        return f"{base}{quote_plus(artist)}/{quote_plus(title)}"
    return f"{base}{quote_plus(artist)}/_/{quote_plus(title)}"


def _search(artist="", title="", kind="artist"):
    """Return (label, url) pairs for the places that have a search page."""
    both = quote_plus(f"{artist} {title}".strip())
    one = quote_plus(title or artist)
    return [
        ("Last.fm", _lastfm(artist, title, kind)),
        ("ListenBrainz", f"https://listenbrainz.org/search/?search_term={one}"),
        ("YouTube Music", f"https://music.youtube.com/search?q={both}"),
        ("Spotify", f"https://open.spotify.com/search/{both.replace('+', '%20')}"),
        ("Bandcamp", f"https://bandcamp.com/search?q={both}"),
        ("Discogs", f"https://www.discogs.com/search/?q={both}"),
        ("Genius", f"https://genius.com/search?q={both}"),
        ("Wikipedia", f"https://en.wikipedia.org/w/index.php?search={both}"),
    ]


def _musicbrainz(kind, mbid, text):
    if mbid:
        path = {"artist": "artist", "album": "release-group", "song": "recording"}[kind]
        return ("MusicBrainz", f"{MB}/{path}/{mbid}")
    typ = {"artist": "artist", "album": "release_group", "song": "recording"}[kind]
    return ("MusicBrainz", f"{MB}/search?query={quote_plus(text)}&type={typ}")


def for_artist(artist):
    """Links for an Artist row."""
    return [
        _musicbrainz("artist", artist.mbid, artist.name),
        *_search(artist=artist.name, kind="artist"),
    ]


def for_release(release):
    """Links for a Release row, with Navidrome first when its id is known."""
    first = release.artists.first()
    name = first.name if first else ""
    links = [_musicbrainz("album", release.mbid, f"{release.title} {name}")]
    if release.nav_id and settings.NAVIDROME_URL:
        base = settings.NAVIDROME_URL.rstrip("/")
        links.insert(0, ("Navidrome", f"{base}/app/#/album/{release.nav_id}/show"))
    return [*links, *_search(artist=name, title=release.title, kind="album")]


def for_track(track):
    """Links for a Track row."""
    text = f"{track.title} {track.artist_text}"
    return [
        _musicbrainz("song", track.mbid, text),
        *_search(artist=track.artist_text, title=track.title, kind="song"),
    ]
