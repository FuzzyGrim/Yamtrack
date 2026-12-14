# Plan traceability

Every requirement in the integration research and the roadmap, with where it stands in 0.5.0. This page exists because earlier releases shipped thin slices of each phase without checking them against the whole list. Each release now closes this table against the plan before it is tagged.

Status words: **done** (shipped and tested), **partial** (shipped with a named gap), **open** (not built, reason given).

## Providers and keys

| Requirement | Status | Notes |
|---|---|---|
| TMDB, TVDB, IGDB, Hardcover, MAL, AniList, MangaUpdates, ComicVine, BGG, OpenLibrary | done | Inherited from the base project |
| Steam library and playtime import | done | Writes ownership, never Planning |
| Steam achievements | done | Per game, needs the server's `STEAM_API_KEY` and a SteamID64 |
| RetroAchievements | done | Per game, user's own web API key, entered per request and not stored |
| SteamGridDB art | done | `STEAMGRIDDB_API_KEY`; never replaces an image you chose |
| OMDb and IMDb dataset lookups | open | IMDb has no API; the ratings CSV import exists. OMDb adds nothing TMDB lacks |
| Provider priority order per media type | open | The base project picks one source per type; a priority list is a larger change to its search |
| UnENVerse connector (secrets backend) | open | Phase 7c. The research itself says one-click approval needs a new endpoint in unv-server, a change in that repository. Env and `*_FILE` secrets work today |

## Stores and servers

| Requirement | Status | Notes |
|---|---|---|
| Epic via legendary | done | File import, or run on the server (`ML_LEGENDARY_CMD`) |
| GOG and Amazon via their backends | partial | Heroic's library cache imports for all three; the GOG and Amazon command-line tools are not run directly |
| Physical media | done | Possessions on any work |
| Jellyfin mirror | done | Plus "Available, not planned" listing (`ML_JELLYFIN_LISTS`) |
| Navidrome mirror | done | Albums as available, API key (`NAVIDROME_URL`, `NAVIDROME_API_KEY`) |
| Plex, Emby, Audiobookshelf, Komga mirrors | open | The research marks them "later" |
| Homepage endpoint | done | `/api/v1/homepage/summary` |

## Listening (replacing Koito)

| Requirement | Status | Notes |
|---|---|---|
| ListenBrainz-compatible submit endpoint | done | |
| Relay to the real ListenBrainz | done | `LISTENBRAINZ_TOKEN`, best effort |
| ListenBrainz sync | done | Hourly with `LISTENBRAINZ_USER` |
| Last.fm, Spotify, ListenBrainz exports, Koito database | done | |
| Navidrome play history | done | Fills gaps when a scrobble link was down |
| Dedupe across sources | done | 5 second window |
| Artist, Rewind, Statistics and Journal | done | Music is in both Statistics and the Journal |
| Manual listen entry | done | |
| Cutover with rollback | partial | The steps are in the docs; switching Navidrome is your call |

## Games and relations (phases 5 and 6)

| Requirement | Status | Notes |
|---|---|---|
| Statuses: Owned, Available, Endless, Active, Lapsed, Retired | done | |
| Play modes, completion flag, runs | done | |
| Identities, rank snapshots | done | |
| Warframe profile import | done | |
| save-file-analyzer adapter | done | Summary JSON upload, or a command (`ML_SAVE_ANALYZER_CMD`) |
| Third-party game plugins | open | Superseded by the research until isolation exists (Phase 9) |
| RecompAchievements | open | The player read endpoints were not found in the research; it needs the maintainers |
| Relation editing, review queue, franchise pages | done | |
| Comic facets and book details, browse | done | |
| Soundtrack links with listen counts | done | |
| Rip queue, order guides, catch-up digest | partial | Release-order guide per franchise; rip queue and digest are open |

## Not in 0.5.0 by decision

Phases 7 to 9 (portable vault and `ml` CLI, reliability work, social, sports, video, MCP, plugins).
