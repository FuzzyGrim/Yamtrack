# Changelog

## 0.10.0

Music is now a full system with two halves, History and Commentary.

### Added

- **History**: Overview, Artists, Albums and Songs, each as Grid or List with search, period and sort. Every artist, album and song has its own page with plays, listening over time, recent listens, albums, a played-through list and outbound links.
- **Commentary**: a take on any artist, album or song (stars in your chosen scale, words, love, tags), one-tap reaction notes on a song or a single listen, and a Commentary feed with filters and search. Takes show under the title in the History lists.
- Artists, albums and songs are real entries. "A • B", "A; B", "A / B" and "A feat. B" become separate artists; Earth, Wind & Fire stays one. A merge form fixes a wrong split. `backfill_music` creates the entries for existing listens.
- **Now playing** display that refreshes itself, fed by ListenBrainz playing_now from Navidrome, Jellyfin or any scrobbler, plus `GET /1/user/NAME/playing-now`.
- **Connections** page: your endpoint, what each source has sent, and the history adapters.
- New history adapters: YouTube Music (Google Takeout) and CSV, beside ListenBrainz, Last.fm, Spotify and Koito/Navidrome.
- Cover art through this server from Navidrome (the key never reaches the browser), then the Cover Art Archive with `fetch_covers`.
- Albums have a work page so a game, film or show can be linked as their soundtrack or source.

### Changed

- The old `/music/artist?name=` address redirects to the artist page.

## 0.9.0

### Changed

- Games take only the basic statuses (Playing, Paused, Dropped, Completed, Endless). Planned, Backlog and Wishlist rows no longer sit in game lists; those are wants.
- Statuses with no end (Planning, Backlog, Wishlist, Owned, Endless...) clear the end date, so moving a game from Playing to Endless no longer asks for one.
- Store imports (Steam, Epic, GOG, local) fill the library only, with cover art. Steam games you never played no longer appear as Playing.
- Grid view shows journal-style cards: poster on the left, text on the right. Status, repeats and score sit under the title, not on the cover.
- Activity rows show the comment itself instead of "Added notes".

### Added

- **Wants**: plan any medium, owned or not, with priority and a date. Plan, Start and Remove on the work page, bulk actions on the Wants page. `migrate_wants` moves old Planning, Backlog and Wishlist rows into wants.
- The work page says whether you hold it, where it is available, and whether it is planned.
- Rating scale setting: 5 stars, 0 to 10, 0 to 10 with a decimal, 0 to 100 or thumbs. Only the display changes.
- Toasts for every save, and a Ctrl+K command palette.
- Library: poster grid, source chips with counts, search, kind filter, and an add-ons filter. `link_addons` links DLC-like entries (soundtracks, packs, expansions) to their base game and hides them from the main library.
- `repair_library` removes never-played list rows and stale end dates (dry run by default).
- Book taxonomy from research papers and academic works to story books.

## 0.8.2

### Fixed

- The diary no longer fails with a server error when an entry has no work.
- Upload photo opens the file picker and shows a popup when the file is over 5 MB.
- Games imported from Steam no longer get an "Imported from Steam" note.
- Browse comics and books shows cover art as a poster grid; a work with no image of its own uses its tracker row's picture (also on franchise pages and the diary).

### Added

- Comments show in place under each review and on the work page, with a form to add one, instead of behind a link.
- `||text||` in a review hides a spoiler until you click it.
- Reviews show the work's status (Completed, In progress, Dropped...) and can be filtered by it. The dated diary lists only finished entries.

## 0.8.1

### Changed

- Franchises find their Wikidata franchise from the TMDB id of a movie or show, so works need no Wikidata id first. A work sitting in a TMDB series is still asked, and the series nests under the franchise it belongs to.

## 0.8.0

Phase 10: the interface is organised around what you write and watch, not around settings screens.

### Added

- **Grouped sidebar**: Diary and journal, Watch, Play, Read, Listen, Events, Video, Collection, Friends. Each opens to its sub-pages (events by type, game library, browse by facet, videos). Media groups stay open.
- **Diary page**: reviews first (poster small, title, stars, your text, spoilers folded, comments), with a dated tab grouped by month. Review text renders bold, italic, links and quotes, escaped first.
- **Videos page** (the add-video form left the game library page).
- **Music in the Journal**: one card per listening day with the track count and top albums.
- **Franchises as a tree** of any depth: Marvel, then the Marvel Cinematic Universe, then Spider-Man (Holland), then films; Spider-Man (Maguire) sits in Marvel outside the MCU. Poster rows, rolled-up progress, add a sub-franchise, move under another (cycles refused). TMDB collections and title series are *series*; only Wikidata media franchises are franchises, and a series nests into the franchise most of its works belong to.
- Steam import on the game library import page. Unplayed Steam games land on the list as Owned, not planned.

### Changed

- Friends and plans, Events, the game library, duplicates and import pages use the main layout, not the Settings layout.
- A saved list filter that matches nothing (for example Wishlist with no wishlisted games) falls back to All with a notice, so My Games is never blank.
- The franchise job now drains the whole library in rounds and remembers each work it asked, instead of the same fifty titles every hour.

## 0.7.1

### Added

- **Rip queue** and **Catch up** pages, linked from Library.
- Backup jobs can run an `after` command (off-site copy) and an `on_failure` command (notification).
- Sidebar links for Friends and plans and for Events.

### Changed

- Franchises has an icon in the sidebar. "Browse comics and books" moved from the sidebar to the Library page links.

## 0.7.0

Phase 9. The plan check is updated in [Plan traceability](docs/project/traceability.md).

### Added

- **Friends and shared plans**: friend requests, plans with members, threaded comments that are private or visible to friends. All access rules live in one tested module.
- **Events**: matches, races, concerts and plays with participants, result and your attendance and rating.
- **Online video**: add a YouTube link; the title and channel come from oEmbed, and a channel contains its videos.
- **MCP server**: `manage.py mcp_server --user NAME` over stdio. Reads are free; applying or undoing a plan needs `approve: true`.
- **Plugin host**: run a plugin as a separate sandboxed process (bubblewrap: no network, read-only plugin folder, empty environment, CPU, memory and time limits), with per-version credential approvals and an audit log.

## 0.6.0

Phases 7 and 8. The plan check is updated in [Plan traceability](docs/project/traceability.md).

### Added

- **Markdown vault**: download your whole ledger as one Markdown file per work, edit it anywhere and import it back. Files carry a version stamp, so a file older than a later change is reported and skipped instead of overwriting it.
- **`ml` command**: bulk edits with a preview. `ml edit` stores a plan, `ml apply` runs it in one transaction and refuses if anything moved, `ml undo` restores it. JSON output and exit codes, `ml describe` for the contract.
- **Backup jobs**: any number of jobs from a TOML policy file (`ML_BACKUP_POLICY`), with database, JSONL and vault parts, a mount check, retention, a checksum and a restore test after every run. A Backups panel in Settings > Advanced shows the runs and has Back up now and Test restore.
- **Status and upgrades**: `/ml/status` for monitors, `manage.py upgrade_check --backup` before an upgrade, and `manage.py bench_library` to time the ledger on a synthetic library.
- The sample Compose file drops all capabilities except the five needed and sets memory and CPU limits.

### Fixed

- JSONL export and backups failed on libraries of about 16,000 works or more because SQLite limits bound variables per query; they now query in chunks.

## 0.5.0

The milestone that closes phases 5 and 6 and the gaps left in the music and integration work. The full plan is checked line by line in [Plan traceability](docs/project/traceability.md).

### Added

- **More statuses** on every list: **Owned, not planned** (you have it, you do not plan to play it), **Available, not planned** (on your Jellyfin server, not on your list), **Endless**, **Active**, **Lapsed** and **Retired**. A store import can put new games on the list as Backlog, Owned or Wishlist, and **Settings > Advanced** can move owned, never-started games out of Planning.
- **Jellyfin titles** you do not track are listed as Available, not planned (`ML_JELLYFIN_LISTS=false` turns it off).
- **Music**: manual listen entry, music in Statistics and the Journal, import of Navidrome play history, a relay of every submission to ListenBrainz and an hourly ListenBrainz sync (`LISTENBRAINZ_TOKEN`, `LISTENBRAINZ_USER`), and a Navidrome album mirror (`NAVIDROME_URL`, `NAVIDROME_API_KEY`).
- **Games**: per-mode status (story, live, endless) with a completion flag, runs, identities and rank snapshots, a Warframe profile import, achievements from a file, Steam or RetroAchievements, a save-file-analyzer adapter, and artwork from SteamGridDB (`STEAMGRIDDB_API_KEY`).
- **Stores**: Heroic library cache import (Epic, GOG, Amazon) and running legendary on the server.
- **Relations**: add links from a work page, a review queue for found links, franchise pages with release order and progress, a soundtrack link with listen counts.
- **Comics and books**: typed facets (origin, format, demographic, publication status, reading direction, colour; authors, ISBN, publisher, pages, narrator) and a browse page.
- **Accounts**: profile photos, six colour themes, and sub-accounts under a main account that the main account can switch into.

### Changed

- The ledger's export, import, sync and Game library are sections of the Settings pages, with the Settings sidebar always visible. The separate "Your data" page is gone.

## 0.3.1

### Added

- Import a Koito database (`koito.db`) from the Music import page or `manage.py import_listens USERNAME koito.db`; repeating it is safe.

### Changed

- **Music** is in the same sidebar group as the other media types and lives at `/<username>/music` (the old `/ml/music/` redirects). The page has a period switcher, stat tiles, ranked lists with bars and a clearer import page.
- The Scorecard workflow reads branch protection with its own token so the Branch-Protection check can score.
- The project description is one sentence about the unified tracker; the governance, roadmap, architecture and security pages are on the docs site.

## 0.3.0

### Added

- **Backlog** and **Wishlist** statuses on every list. A store library import puts games on the Games list as Backlog (or Wishlist) and never as Planning.
- **Music**: your own listening history. A ListenBrainz-compatible endpoint (`/1/validate-token`, `/1/submit-listens`) so Navidrome and other scrobblers can submit straight to MediaLedger, with your API token.
- Imports from ListenBrainz exports, Spotify extended streaming history and Last.fm, as a file, a zip, `manage.py import_listens`, or an hourly Last.fm sync (`LASTFM_API_KEY`, `LASTFM_USER`).
- The same listen seen by several sources within 5 seconds is stored once with every source kept.
- Music overview, artist pages, a yearly Rewind and a Homepage summary endpoint (`/api/v1/homepage/summary`).
- The logo in the sidebar and on the sign-in pages.
- An image download count badge in the README, refreshed daily from the public package page.
- A Fuzzing page that labels every kind of fuzzing used (mutation, generation, coverage-guided, black, gray and white box), a link to the Doxygen code reference in the site menu, and fuzz tests for the new parsers, importers and endpoint.

### Changed

- The diary page is gone. **Game library** and **Your data** moved from the sidebar to Settings.
- Title matching keeps Japanese and other non-Latin titles apart instead of reducing them to nothing.


## 0.2.1

- The duplicates page no longer pairs titles that differ only in `!` or `?` marks, such as two seasons of one anime.

## 0.2.0

### Added

- Import a store library (Epic through `legendary list --json`, or any CSV or JSON list with store, title and optional id, kind, date and price). It records ownership only, matches games you already have by title, and never adds to Planning. Safe to repeat.
- Physical copies on the title page: form, shelf, condition, barcode and price.
- A duplicates page that finds works with the same title once case, accents and edition words are ignored, and merges them. Merging moves every entry, rating, ownership row and link onto the chosen work.
- Property tests and a fuzz harness for the new parsers.

### Fixed

- A rating of `NaN` or `Infinity` no longer causes a server error.

## Also in this version

- Added an Atheris fuzz harness for the import parsers (`fuzz/fuzz_ledger.py`).
- The documentation site moved to https://medialedger.darthdemono.com/.

## 0.1.0

First release. It is an early version: expect breaking changes and keep your own backups.

### Added

- Catalog, ledger, ownership and relations, alongside the classic lists, with a backfill from them that can be repeated safely.
- Diary, title page, ownership library and a "Your data" page.
- Half-star ratings and Markdown reviews with spoiler hiding.
- Steam ownership recorded as entitlements, without adding never-played games to Planning.
- Jellyfin mirror as availability, never as ownership.
- TMDB collection and Wikidata series relations.
- JSONL export and import (exact, repeat-safe, all-or-nothing), Markdown export and import.
- Daily backups (`ML_BACKUP_DIR`) and a restore command.
- A nightly comparison of the classic lists with the diary.
- Doxygen code reference and a documentation site on GitHub Pages.
- Signed container image and signed release files with build provenance.

### Changed

- Background jobs run inside the web process: no separate worker and no Celery. Idle memory fell from about 296 MiB to about 146 MiB.
- The home page orders and slices in the database, so a 20,000-item library renders in about 0.3 s.
- Import logs no longer print user identifiers.
- Base images are pinned by digest.
- New name, logo and documentation.
