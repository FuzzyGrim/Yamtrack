# Connections

What each service can do with MediaLedger. **File** means you upload an export. **Pull** means MediaLedger asks the service, once or on a schedule. **Push in** means the service or a player sends to MediaLedger. **Write back** means MediaLedger changes something on the service; all of it is off until you turn it on. **Export** is a file the service can import.

## Watching and reading

| Service | File | Pull | Push in | Write back | Export |
| --- | --- | --- | --- | --- | --- |
| MyAnimeList | | By username | | | XML |
| AniList | | By username or sign-in | | Anime status, progress and score | |
| Kitsu | | By username | | | |
| Trakt | Trakt export | By username or sign-in | | Watched history | |
| Simkl | | Sign-in | | Watched history | CSV |
| IMDb | CSV | | | | |
| Letterboxd | CSV | | | | CSV |
| Goodreads | CSV | | | | CSV |
| StoryGraph | CSV | | | | |
| HowLongToBeat | CSV | | | | |
| Yamtrack | CSV | | | | CSV |
| Jellyfin | | History, available titles, playing now | Webhook | Played state, collections | |
| Plex | | Available titles | Webhook | | |
| Emby | | Available titles | Webhook | | |
| Kodi | | | Webhook | | |
| Audiobookshelf, Komga | | Available titles | | | |
| Radarr, Sonarr | | Server and download state | | | |
| Seerr | | | | Requests a title | |

The Plex, Emby, Audiobookshelf and Komga mirrors have not been tried against real servers yet.

## Music

| Service | File | Pull | Push in | Write back |
| --- | --- | --- | --- | --- |
| Navidrome | `navidrome.db` | Database, albums, playing now, loved songs | ListenBrainz submit | Loved songs, playlists |
| Last.fm | Recent tracks JSON | Hourly | Submit endpoint at `/2.0/` | New plays and loves |
| ListenBrainz | Export | Hourly | Submit endpoint at `/1/` | New plays |
| Spotify | Streaming history | | | |
| YouTube Music | Google Takeout | | | |
| Koito | `koito.db` | | Its API is answered for clients | |

## Games

| Service | File | Pull | Push in |
| --- | --- | --- | --- |
| Steam | | Library, achievements, playing now | |
| Heroic | Library cache (Epic, Amazon) | | Playing now and playtime, through the watcher |
| Epic (legendary) | `legendary list --json` | Run on the server | |
| Any other tool | | | [Playing now endpoint](api/playing-now.md) |
| RetroAchievements, SteamGridDB | | Achievements, artwork | |

## Metadata

Titles, covers and scores come from TMDB, MyAnimeList, MangaUpdates, IGDB, Open Library, Hardcover, Comic Vine, BoardGameGeek, TheTVDB and OMDb. Keys are listed in [Provider keys](configuration.md).

## Setting them up

- [Media imports](media-imports.md) for Trakt, Simkl, AniList and Steam
- [Connect](connect.md) for Jellyfin, Navidrome and phone scrobbling
- [Recommended stack](stack.md)
- [Environment variables](env-variables.md)
