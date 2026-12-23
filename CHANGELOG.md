# Changelog

## Unreleased

- A profile photo can be a link to a picture you already host, so no second copy is stored.

- The profile photo loads for visitors on a public profile.

- A game held in the "local" store shows no store label.

- Popups opened from a list row cover the screen again instead of opening inside the row.
- Phones no longer zoom into form fields, buttons show a pointer, native date pickers and scrollbars are dark, and uploaded avatars keep the right way up.
- The same title in two sections of the public page no longer shares one popup; buttons and fields that had only an icon now have a name.

- The lyric card keeps lyrics and your commentary apart: your words sit in their own box, sized to their length, and are no longer cut at 400 characters.
- Share cards can be drawn in six fonts, picked on each card, with your default under Preferences.
- The "Lyric share card" button no longer covers the line above it.

- A sync or repeated webhook no longer brings back what you deleted, restores a value you replaced, or counts one play twice.
- Spoilers stay hidden in notes, comments and feeds; merging an entry no longer returns an error.
- Long names no longer widen pages or split words on narrow screens.
- The "+" button on game cards works, history entries written by a sync can be deleted, and hand-made entries no longer offer a metadata sync.
- Settings > Advanced has a problem report to attach to a bug report: what failed and where in the code, with no titles, names, addresses or keys. `manage.py diagnostics` prints it too.
- A calendar refresh no longer fails when a provider lists one episode number twice.
- Cards keep less empty space beside their buttons, and cards in a row are the same height.

## 0.11.0 - 2026-12-22

TV, anime and films line up as one Watch family.

### Before you upgrade

- Breaking: the old account token now works only in webhook addresses. Scripts, scrobblers, the game watcher and anything else that sent it need an API key with the matching scope (Settings, API keys), for example `listens:submit`. `ML_LEGACY_TOKEN=true` turns the old behaviour back on while you move them.

### Fixed

- Jellyfin sync no longer lowers progress you entered by hand, and dates what it adds by when it was played.
- Saving an entry no longer dates it today: tick "I watched it today" (or played, read) when you did. Recent activity lists a finish only when it is dated.
- Heroic games that had already closed no longer show as playing, and Heroic's own artwork is used instead of a guess.
- A title or episode you delete stays deleted: Jellyfin sync only brings it back if it is played again afterwards.
- Albums imported twice show their cover on every copy.
- Dates you change or clear now reach the journal's copy too.
- Searching no longer fails when a game result is one you already track, and `/serviceworker.js` no longer errors.
- The stylesheet is rebuilt, so the listening clock's bars grow upward again.
- Long record fields and dates stay inside cards and list rows, also on phones.
- Find a setting searches the settings themselves and jumps to them, and looks like the other inputs.
- The bulk edit bar has a Cancel button and closes with Escape.
- Saving a rating from a dialog keeps your place on the page.
- Home, Recent activity lists only what you watched, played, read or heard. Ratings, comments and edits stay in the Journal.
- A provider asking to wait for hours now fails the request instead of holding the page.
- The GOG library cache from Heroic imports, and top albums show their covers.
- Finished manga, books and comics no longer print their page or chapter count, and ratings follow your scale on every screen.
- What a title is held on sits on its own line on cards and rows.
- The start date and the end date each have their own "how exact" setting, so an unknown start can sit next to an exact end.

### Added

- Achievements can be added, edited and deleted by hand, on a game's page or the Achievements page. Imports leave them alone.
- A live game session adds its minutes to the game you track, and the PC watcher sees games started from Heroic.
- Music in the main search, a "+" on the Library page, one rating for a range of seasons, and new episodes on Catch up.
- The add and edit screens set game platforms (Android and iOS apart), cover, name, release year, anime format, copies held, pace, moods, warnings, hiding and who sees it. A chosen cover and platforms survive every sync.
- Imports can be previewed without saving, and every import now has a report (added, changed, unsure, failed), an undo button and a "rate and date" queue with swipe to skip.
- Optional write-back, off by default: mark watches in Jellyfin, add them to Trakt or Simkl, update anime on AniList, love songs on Last.fm, and sync loved songs with Navidrome.
- Navidrome playlists from a date range, Jellyfin collections from franchises, a Kodi webhook, and saved views listed as smart lists.

- The sidebar has up to three levels: Watch, Play, Visual books (comics, manga, manhwa, manhua), Reading (books, academic, fanfic, other), Listen (music, podcasts), Sports and Events. Settings, Sidebar hides, renames and reorders any group or entry.
- A podcasts page to add, list and log. Sports events and follows take a sport, and each followed sport gets its own entry.
- Settings, Lists: choose the statuses offered per media type. A status already in use stays available.
- Lists sort by date added and release date, also over the API. A MyAnimeList import fills the comic origin unless you set one. New book category: Fanfic.
- Settings, Public pages: switch off public sections (home, journal, library, music, games, other lists, shared entries, feeds, llms.txt) and fields (ratings, dates, notes, holdings). Everything that was public stays public until you untick it.
- Exports: a Yamtrack compatible CSV, a full zip of your own data, and a Simkl CSV.
- Imports: Letterboxd diary or reviews CSV, and StoryGraph library CSV.
- Plex, Emby, Audiobookshelf and Komga mirrors (not yet tried against real servers), OMDb ratings, visual novel and board game details, subscriptions and cost per hour.
- What next can filter by mood and length. Vimeo, Twitch and yt-dlp video links.
- Signed plugins, install from an https zip, and server side fetching for network plugins from an allowlist.
- Encrypted backups and WebDAV upload. Add a book or paper by DOI, arXiv id or ISBN.
- REST: the remaining routes of the API roadmap, including listens, takes, notes, game runs, plans, profiles, imports and preferences.
- Public profiles have an `llms.txt`, and their JSON-LD names each entry by medium (movie, series, game, book, music recording). Both are served only when the profile is public.
- Sharing: copies and wants have their own audience, entries and lists can be shared with anyone who has the link, and comments can be for a friend group or public.
- Friends feed, reactions, notifications, a compare page, plan reminders, readable list addresses, preview images and a read-only `shared.json`. Shared lists show each member's status and rating as far as they share it.
- Select mode on Grid and List with preview and undo, status and rating cells in the List view, tags, and saved views.
- A time unit preference, a design token file and a backdrop on work pages.
- An optional stylesheet for your own public pages, limited to colours, fonts and spacing.
- Koito-compatible web API: export, the read routes, catalogue editing, listens, account and purge.
- A Last.fm-compatible submit endpoint at `/2.0/`, beside the ListenBrainz one.
- Story share cards with up to four lyric lines, when Navidrome is connected.
- Provider API keys from Settings, environment variables, `_FILE` secrets or an UnENVerse vault.
- REST reads for listens, music statistics, library ownership and relations. Keys are now limited to their scopes on `/api/v1`.
- Activity stream, side rail, phone bottom bar, list column picker and density.
- Plan answers, votes, planned dates and calendar feeds; followed fixtures, spoiler folding, key moments.
- Achievements, yearly rewind, taste profile, weekly catch-up digest, YouTube history import, Letterboxd, MAL and AniList exports.
- REST: works, logging, rating, diary, wants, copies, rip queue, catch-up, videos, sports events, exports and plugins.
- What next, parity report, Courses and Plugins pages; a preferred search source per medium; Goodreads export.
- YouTube playlist and channel links; next-day alerts for followed fixtures.
- Backup jobs can copy to a second folder. The entrypoint no longer rewrites system files.
- Sharing per entry, rating and words (only me, friends, a friend group, public), friend groups, shared and public lists, and Atom feeds of public entries and lists. Nothing is shared until you choose it.
- "Watched together" on a plan logs an entry for everyone who answered in.
- Bulk edit page with preview and undo, editions on work pages, work history on work pages, book categories, a component gallery.
- Logs, comments, plans and bulk edits show in the Journal and on Home.
- Settings, Lists: choose which statuses list pages hide, show Wants in the sidebar, and decide whether guessed add-ons hide before you accept them.
- Weekly catch-up: on or off, weekday, days back and ahead, and media kinds.
- Calendar links with their own read-only key, created and revoked under API keys. Breaking: old feed links that use the account token stop working.

### Fixed

- "Playing now" on a public home no longer shows entries you hid. Once anything is hidden from a visitor, names that match nothing you track are left out too.
- Ratings follow your chosen scale, and saving shows a confirmation.
- Game add-ons stay out of the games list; guessed ones wait in the review queue.
- Joined artist credits count separately.
- A backup job whose mount check or write fails after the first folder is now reported as failed.
- `ML_TOKEN` limits the `ml` command and the MCP server to an API key's scopes, and both keep an audit log (`ml audit`).

### Also in this release: the Watch family

#### Added

- Anime has a format (show, film, OVA, special) from MyAnimeList. The Anime list filters Shows, Movies and OVA and specials, and the sidebar lists Anime Shows, Anime Movies and Anime Specials. An hourly job fills the format of new entries.
- The Movies page links to the anime films you track.
- Episodes have their own rating. The watch form takes a rating and a comment, and the season page shows them for each episode.
- A rated or commented episode can be downloaded as a share card.
- Anime parts: seasons, films and specials that MyAnimeList lists as separate entries now sit under their first show (Steins;Gate holds its special, its film and Steins;Gate 0). `group_anime_parts` plans it (dry run) and `--apply` links it; Anime Specials and TV Seasons left the menu, and the work page lists Seasons, Movies and Specials.
- Franchises show how much of each is done, with a percent, and `franchise_outline FILE` builds a nested tree (headings nest, bullets are works) such as Marvel with MCU, Spider-Man and X-Men inside it.
- Statistics shows an Episode ratings panel: how many episodes you rated, the average and the best.
- Watch commentary: one page with every comment on films, shows, seasons, episodes and anime, with a share card for each.

#### Changed

- Share cards: the 9:16 shape keeps Instagram safe zones and sets long comments larger, 1:1 fits far more text, spoilers keep the exact layout when shown or hidden, commas stay visible, and games and music show play time and a game's ID or username.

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
