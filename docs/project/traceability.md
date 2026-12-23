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
| OMDb and IMDb dataset lookups | partial | OMDb ratings with an optional key; IMDb has no API, the ratings CSV import exists |
| Provider priority order per media type | done | The chosen source first, then the rest when it fails or finds nothing |
| UnENVerse connector (secrets backend) | partial | Phase 7c, see below. The research itself says one-click approval needs a new endpoint in unv-server, a change in that repository. Env and `*_FILE` secrets work today |

## Stores and servers

| Requirement | Status | Notes |
|---|---|---|
| Epic via legendary | done | File import, or run on the server (`ML_LEGENDARY_CMD`) |
| GOG and Amazon via their backends | partial | Heroic's library cache imports for all three; the GOG and Amazon command-line tools are not run directly |
| Physical media | done | Possessions on any work |
| Jellyfin mirror | done | Plus "Available, not planned" listing (`ML_JELLYFIN_LISTS`) |
| Navidrome mirror | done | Albums as available, user and password (`NAVIDROME_URL`, `NAVIDROME_USER`, `NAVIDROME_PASSWORD`) |
| Plex, Emby, Audiobookshelf, Komga mirrors | partial | Built from the official API docs with mocked tests; not tried against a real server |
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
| RecompAchievements | open | The player read endpoint needs an internal key; keys for community tools are not offered yet |
| Xbox, PSN, Guild Wars 2, Blizzard achievements | open | No public personal API (Xbox, PSN) or official docs that could be verified (the others). Steam and RetroAchievements work |
| Relation editing, review queue, franchise pages | done | |
| Comic facets and book details, browse | done | |
| Soundtrack links with listen counts | done | |
| Rip queue, order guides, catch-up | done | Rip queue (owned discs not on a server), release-order guide, Catch up page for followed franchises; no push notification of the catch-up list |

## Phase 7: portability and automation (0.6.0)

| Requirement | Status | Notes |
|---|---|---|
| Full Markdown vault with version stamps | done | Every tracked work, index, wikilinks, stamp-checked import. Obsidian Bases files are not generated |
| `ml` command with plan, apply and undo | done | A Django command with a JSON envelope and exit codes. It calls the database directly, not the REST API |
| Per-token scopes and audit log for the CLI | done | `ML_TOKEN` limits the `ml` command and MCP server to a key's scopes; both keep an audit log |
| UnENVerse connector | partial | `NAME_FILE` secrets and `unv exec` work. One-click approval needs a new endpoint in unv-server, a change in that repository |

## Phase 8: reliability (0.6.0)

| Requirement | Status | Notes |
|---|---|---|
| Configurable backups | done | TOML jobs: parts, folder, keep, schedule, mount check, checksum |
| Restore tests | done | Run after every backup and on demand |
| Backup targets over rclone, restic or borg, encryption, bandwidth limits, notifications | partial | A second folder (`copy_to`, checksum-checked) is built in; an `after` command covers rclone, restic or borg if installed in the container. Built-in encryption and WebDAV upload; no bandwidth limits or other remote targets |
| Profiling against targets | done | `bench_library`; it found and fixed a failing JSONL export and a slow vault export at 20,000 works |
| CI performance gate | open | Needs a workflow change, which must be its own change |
| Health checks | done | `/health/` and `/ml/status` |
| Upgrade tooling | done | `upgrade_check --backup` |
| Hardening | partial | Capabilities dropped, no-new-privileges, memory and CPU limits, tested. The entrypoint no longer rewrites system files, so a read-only root should work with tmpfs mounts; not yet run in a container |
| Multi-arch images | partial | The workflow builds amd64 and arm64; it has not run on real arm64 hardware |

## Phase 9: expansion (0.7.0)

| Item | State | Note |
| --- | --- | --- |
| Friends, shared plans, threaded comments | done | One query layer (`social/access.py`) with tests for strangers, replies and membership |
| Public profiles, cross-instance following | open | Out of plan (cross-instance); public profiles not built |
| Sports and other events | done | Event and attendance, by hand; followed competitions and teams get fixtures from TheSportsDB and a next-day alert |
| Online video | partial | YouTube videos, playlists and channels; Vimeo, Twitch (with the Twitch app keys) and other sites through your own yt-dlp. No Nebula |
| MCP server | done | stdio, five tools, approval required for writes; no network transport |
| Isolated plugins | partial | bubblewrap sandbox, approvals, audit log, limits, catalogue page, sample plugin, signatures, install from an https zip, server side fetch from allowed hosts; not usable in a default Docker container |

## Not in 0.7.0

See the open rows above and the table below.

## Phases 12 to 15: what is left

| Phase | Done | Not built, and why |
|---|---|---|
| 12 sports and video | Follows with fixtures, alerts, .ics, classic shelf, key moments; videos, playlists, channels, Takeout history | football-data.org and YouTube Data API (need keys), OpenF1 and Cricsheet sources, Nebula, podcast RSS |
| 13 coverage | Source order with fallback, audiobook facet, courses page, Plex, Emby, Audiobookshelf and Komga mirrors, OMDb, visual novel and board game details, subscriptions, cost per hour | The mirrors are untested against real servers |
| 14 insight | Rewind with a static page, taste, what next (by medium and ownership), parity report, Letterboxd, MAL, AniList and Goodreads exports, what next by mood and length, Steam rarity | RecompAchievements, Xbox and PSN (no route), rank auto-fetch |
| 15 platform | Plugin catalogue and sample, second backup folder, read-only root in the entrypoint, llms.txt and JSON-LD, signed plugins, install from URL, allowlisted plugin fetches, encrypted and WebDAV backups, DOI, arXiv and ISBN lookups, the REST API roadmap | ActivityPub (out of plan), arm64 hardware run, CI performance gate, UnENVerse one-click (needs unv-server), a read-only root run in a container |

## TV, anime and films (0.11.0)

Mediums: TV Shows, TV Seasons, TV Episodes, Movies, Anime Shows, Anime Seasons, Anime Episodes, Anime Movies. Anime seasons are anime entries placed under a show with an anime link; episodes are rows inside a season.

| Requirement | Status | Notes |
|---|---|---|
| Library, Grid, List | done | Every list has both layouts; Anime splits into Shows, Movies and OVA and specials by MAL format (`?kind=`), and the sidebar has an entry for each |
| Work page | done | Season pages list episodes with their rating, comment and share card |
| Anime films under Movies | done | The Movies page links to the anime films; they stay anime entries so MAL stays the source |
| Episode rating and comment | done | `Episode.score` and notes on the watch form; shown on the season page; exported and imported with the CSV |
| Commentary | done | Watch commentary page lists every comment on films, shows, seasons, episodes and anime, each with a share card |
| Share cards | done | 1:1 and 9:16 for films, shows, seasons, anime and episodes (titled S1E2) |
| Statistics | done | The inherited statistics cover shows, seasons, episodes, anime and films; an Episode ratings panel lists the count, the average and your best episodes |
| Journal | done | The feed and overview include every watch type |
| Import | done | Trakt, Simkl, MAL, AniList, Kitsu, IMDb, Jellyfin history (anime episodes map to MAL) and the CSV |
| Export | done | CSV carries episodes with their rating |
| Airing calendar and .ics | done | The inherited calendar page and per-user .ics link already cover shows and anime |
| Jellyfin mirror | partial | Series are mirrored and listed as Available; seasons count through their series |

## Unreleased: sharing, lists and pages

| Requirement | Status | Notes |
|---|---|---|
| Visibility of copies and wants, link-only audience | done | Removing the audience revokes a link. A link works on a private profile too |
| Private, friends, group and public comments | done | Public comments on a private profile reach friends only |
| Friends feed, reactions, notifications, compare page, plan reminders | done | Linked from Friends and plans. Apprise is used when a member has URLs |
| Shared lists with each person's status and rating, slugs, preview images, shared.json | done | A member's standing shows only as far as their own sharing allows |
| Public profile layout modules, theme editor, embeds, external identities, household profiles | open | Not in this round |
| Select mode, inline cells, tags, saved views | done | Cells cover status and rating |
| Time units, preference list, design tokens | partial | The utility sheet is still prebuilt and themes.css keeps its own colours; the Dockerfile ships no CSS build tool |
| Work page backdrop | done | TMDB backdrop, else the cover blurred |
| Page budgets | partial | The first page of a list is bounded and tested; timings need a browser |
