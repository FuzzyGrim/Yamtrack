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
| UnENVerse connector (secrets backend) | partial | Phase 7c, see below. The research itself says one-click approval needs a new endpoint in unv-server, a change in that repository. Env and `*_FILE` secrets work today |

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
| History: artists, albums, songs, each with a page | done | Grid and List, plays over time |
| Commentary: takes, notes, love, tags, feed | done | Private; a visibility column is stored for later |
| Artist split and merge | done | Bullet, semicolon, slash and feat. split; merge form |
| Now playing display and playing-now endpoint | done | Needs a player pointed at /1/ |
| Connections page and YouTube Music and CSV adapters | done | |
| Cover art | done | Navidrome through this server, then `fetch_covers` |
| Cutover with rollback | partial | The steps are in the docs; switching Navidrome is your call |

## Games and relations (phases 5 and 6)

| Requirement | Status | Notes |
|---|---|---|
| Statuses: Owned, Available, Endless, Active, Lapsed, Retired | done | |
| Play modes, completion flag, runs | done | |
| Identities, rank snapshots | done | |
| Warframe profile import | done | |
| save-file-analyzer adapter | done | Summary JSON upload, or a command (`ML_SAVE_ANALYZER_CMD`) |
| Third-party game plugins | partial | The isolated host exists (Phase 9); no game plugin is shipped or distributed |
| RecompAchievements | open | The player read endpoints were not found in the research; it needs the maintainers |
| Relation editing, review queue, franchise pages | done | |
| Comic facets and book details, browse | done | |
| Soundtrack links with listen counts | done | |
| Rip queue, order guides, catch-up | done | Rip queue (owned discs not on a server), release-order guide, Catch up page for followed franchises; no push notification of the catch-up list |

## Phase 7: portability and automation (0.6.0)

| Requirement | Status | Notes |
|---|---|---|
| Full Markdown vault with version stamps | done | Every tracked work, index, wikilinks, stamp-checked import. Obsidian Bases files are not generated |
| `ml` command with plan, apply and undo | done | A Django command with a JSON envelope and exit codes. It calls the database directly, not the REST API |
| Per-token scopes and audit log for the CLI | open | The command runs as the server administrator; plans are stored |
| UnENVerse connector | partial | `NAME_FILE` secrets and `unv exec` work. One-click approval needs a new endpoint in unv-server, a change in that repository |

## Phase 8: reliability (0.6.0)

| Requirement | Status | Notes |
|---|---|---|
| Configurable backups | done | TOML jobs: parts, folder, keep, schedule, mount check, checksum |
| Restore tests | done | Run after every backup and on demand |
| Backup targets over rclone, restic or borg, encryption, bandwidth limits, notifications | partial | A job can run an `after` command (your own rclone, restic or borg, if installed in the container) and an `on_failure` command; a failed `after` marks the run failed. No built-in targets, encryption or bandwidth limits |
| Profiling against targets | done | `bench_library`; it found and fixed a failing JSONL export and a slow vault export at 20,000 works |
| CI performance gate | open | Needs a workflow change, which must be its own change |
| Health checks | done | `/health/` and `/ml/status` |
| Upgrade tooling | done | `upgrade_check --backup` |
| Hardening | partial | Capabilities dropped, no-new-privileges, memory and CPU limits, tested. A read-only root filesystem fails because the entrypoint rewrites system files at start |
| Multi-arch images | partial | The workflow builds amd64 and arm64; it has not run on real arm64 hardware |

## Phase 9: expansion (0.7.0)

| Item | State | Note |
| --- | --- | --- |
| Friends, shared plans, threaded comments | done | One query layer (`social/access.py`) with tests for strangers, replies and membership |
| Public profiles, cross-instance following | open | Out of plan (cross-instance); public profiles not built |
| Sports and other events | done | Event and attendance, by hand; no data feed (no source verified) |
| Online video | partial | YouTube links with oEmbed titles and channel containers; other sites and playlists open |
| MCP server | done | stdio, five tools, approval required for writes; no network transport |
| Isolated plugins | partial | bubblewrap sandbox, approvals, audit log, limits; network-using plugins refused, no signing, no registry, not usable in a default Docker container |

## Not in 0.7.0

Nothing from the plan remains unstarted; the open rows above are decisions or need hardware, a data source or an image change.
