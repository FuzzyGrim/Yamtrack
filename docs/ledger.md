# Your ledger

The ledger has no page of its own in the sidebar: **Music** sits in the same group as the media types (address `/<username>/music`, like `/<username>/game`), and **Game library** and **Your data** live under Settings. They sit beside the classic lists and read from the same data.

## Entries

Open a title page and use **Log** to add a viewing, play or read with a date, a rating (0.5 to 5 stars) and a short note. The overall rating follows your latest entry until you set it by hand.

## Game statuses

Besides Planning, In progress, Completed, Paused and Dropped, every list has these statuses:

- **Backlog**: you own it and will play it.
- **Owned, not planned**: you have it and do not plan to play it.
- **Wishlist**: you do not own it yet.
- **Available, not planned**: it is on your Jellyfin server and you do not plan to watch it.
- **Endless**, **Active**, **Lapsed**, **Retired**: for games with no ending, or played live.

Importing a store library puts games on the Games list as Backlog, Owned or Wishlist (you choose), never Planning. A game you already track keeps the status it has. **Settings > Advanced > Tidy Planning** moves owned, never-started games out of Planning in one click.

With `JELLYFIN_URL` and `JELLYFIN_API_KEY` set, titles on the server that you do not track are added as Available (`ML_JELLYFIN_LISTS=false` turns this off).

### How you play a game

A game page has a **How you play it** section. Story, live and endless play each keep their own status, so a game can be Finished as a story and still Active live. A completion flag (100 percent, platinum, mastered) is separate. You can add runs, identities with rank snapshots (so a rank curve builds up), and achievements. Imports: a Warframe profile JSON, an achievements JSON, a save-file-analyzer summary (or set `ML_SAVE_ANALYZER_CMD` to run it), Steam achievements with the server's `STEAM_API_KEY`, RetroAchievements with your own key, and cover art from SteamGridDB (`STEAMGRIDDB_API_KEY`).

## Ownership and availability

A title page can show chips for how you have it:

| Chip | Meaning |
|---|---|
| Owned, Owned (free claim), Owned (physical) | A purchase, a store claim or a disc |
| Free to play | Free to play, not owned |
| Via subscription | Available while you subscribe, never counted as owned |
| Shared | Family sharing |
| Previously owned | Sold or expired |
| On server | Present on a connected Jellyfin server |

The **Game library** page (Settings) lists entitlements and can show only games you own but have never played, or only what you have through a subscription.

Set `JELLYFIN_URL` and `JELLYFIN_API_KEY` to mirror a Jellyfin server every six hours (titles are matched by their TMDB id). The Steam import records ownership and no longer adds never-played games to Planning; set `ML_STEAM_OWNERSHIP=False` for the old behaviour.

## Importing a store library

**Settings > Game library > Import a store library** records what you own from a store export. Games land on the Games list as Backlog (or Wishlist, which records no ownership), never Planning, and importing the same file again changes nothing. A bad row stops the whole import so you never get half a library.

| Format | What to upload |
|---|---|
| Epic Games | the output of `legendary list --json` (DLC is skipped) |
| CSV | a header row with `store`, `title` and optional `store_id`, `status` (Backlog or Wishlist), `kind`, `acquired_on`, `price`, `currency` |
| JSON | a list of objects with the same fields |

A game already in your catalog is matched by store id, then by title (case, accents, trademark signs and words like "Deluxe Edition" are ignored). Otherwise a new game is created. `kind` is one of purchase, key, free_claim, free_to_play, subscription, family_share.

## Physical copies

The title page has a **Physical copies** box: form (disc, cartridge, book), shelf, condition, barcode and price.

## Duplicates

**Settings > Game library > Find duplicates** lists works of the same kind with the same normalised title. Choose which one to keep and press merge: entries, ratings, ownership, links and ids move onto it, clashes keep the kept work's value, and the other work is deleted. This cannot be undone, so take a backup first.

## Relations

Works can be linked as prequel, sequel, adaptation and similar, from the **Links** section of any work page. A job adds TMDB collections and Wikidata series automatically and keeps the source of every link; **Review queue** lists links waiting for your accept or reject. **Franchises** shows each franchise by media type with your progress and a release-order list. Games, films and shows can link a soundtrack album and show how often you played it. Comics and books have typed facets (origin, format, demographic, publication status, reading direction, colour; authors, ISBN, publisher, pages, narrator) and a **Browse** page to filter by them.

## Your data

- **Export JSONL** is exact. Importing it into an empty instance rebuilds the same data, and importing it twice changes nothing.
- **Export Markdown** gives one readable file per title with your rating, tags and review.
- **Download vault** gives the whole ledger as a Markdown vault: one file per work in a folder per media type, an `index.md`, frontmatter with the archive keys plus `ml_id`, `ml_version`, status and rating, your review as the body and `[[wikilinks]]` to related works. Edit a file in any editor and import the zip again (Import Data, "Import vault zip"). A file is applied only while the work has not changed since the export: its `ml_version` stamp must still match. A file written against older state is reported as changed and skipped, so a newer change is never overwritten.
- **Sync with your lists** (Settings > Advanced) copies what you track in the classic lists into the ledger. It runs every hour as well.

These sections live inside Settings (Import Data, Export Data, Advanced) and Game library is part of Settings too.

## Command line

`python manage.py ml` makes bulk edits that you can preview. It takes `--user` and prints JSON `{ok, command, data}`; run `ml describe` for the contract.

```bash
docker exec medialedger python manage.py ml ls --user me --select 'kind=game status=Planning'
docker exec medialedger python manage.py ml edit --user me --select 'kind=game status=Planning' --set status=Backlog
docker exec medialedger python manage.py ml apply --user me 12
docker exec medialedger python manage.py ml undo --user me 12
```

`edit` only stores a plan and shows every change. `apply` runs it in one transaction and refuses (exit 6) if any row changed since the plan was made; more than 100 changes need `--yes` (exit 8). `undo` puts the old values back under the same check. Selectors: `kind=`, `status=`, `title~`, `rating>=`, `rating<=`, `rating=`. You can set `status` and `rating`. Exit codes: 3 not found, 6 conflict, 8 needs `--yes`, 10 invalid. Batches are limited to 1000 rows.

Set the `ML_TOKEN` environment variable to an API key to limit `ml` and `mcp_server` to its scopes: `library:read` to read, `library:write` to plan, apply and undo. Without it they act as the named user. Every call is logged, and `ml audit --user me` shows the last 50.

## Public pages

A profile is private until you turn that off. A public one also serves `/u/<name>/llms.txt`, and you can add a stylesheet under Settings, Account: colours, fonts, borders and spacing only, with no `@` rules, quotes or external files. It applies to your pages alone.

## Friends, plans and comments

**Social** (`/ml/social/`) is for a household or a few friends on one server, not a network. Send a friend request by username; it becomes a friendship when the other person accepts (or when both of you ask). A **shared plan** has an owner, members the owner adds from their friends, and works any member can add and tick off. A **comment** on a work (the "Comments" page, `/ml/social/work/<id>/comments`) is private by default, or visible to friends, can be a spoiler and can be replied to. Access is decided in one place (`social/access.py`): a non-member gets no plan, and you cannot reply to a comment you cannot see. Cross-instance following stays out of the plan.

## Events

**Events** (`/ml/events/`) are matches, race sessions, concerts and plays. They are not works: each has a time, venue, competition, season, participants and result, and you set Planned, Attended or Watched, a half-star rating and a note. Add them by hand, or follow a competition or team with its TheSportsDB id and fixtures and results arrive twice a day. With the daily digest on, the next day's followed fixtures are pushed to your notification addresses, without scores.

## Online video

The Library page has **Add video**. Paste a YouTube link (watch, youtu.be, shorts) and MediaLedger reads the title and channel from YouTube's public oEmbed, makes a Video work, links it from its channel (a channel is a work that "contains" its videos) and plans it. Adding the same link again changes nothing. A playlist link (`/playlist?list=`) or channel link (`/channel/UC...`) makes a container and adds the videos in YouTube's public feed, which holds the latest 15; adding it again picks up new ones.

## MCP server

`python manage.py mcp_server --user me` speaks the Model Context Protocol over stdin and stdout, for one local user, with no network port. Start it from an MCP client as a local command, for example `docker exec -i medialedger python manage.py mcp_server --user me`. Tools: `library_search` and `work_get` (read only), `plan_create` (a preview, writes nothing), and `plan_apply` and `plan_undo`, which refuse unless the call carries `approve: true`. The client should only set that after you said yes. Plans use the same drift check as the `ml` command.

## Plugins

A plugin is a separate program with a `manifest.json` (id, version, entry file, declared credential fields, limits). `python manage.py plugin check|approve|revoke|run|audit FOLDER --user me` manages it. Every run happens inside **bubblewrap** with all namespaces unshared (so no network), the plugin folder read-only, a scratch folder, an empty environment, and CPU, memory, file size and time limits. A credential reaches a plugin only after `plugin approve --yes --field NAME` for that exact version, and goes in on stdin, never in the environment. Every approval, run and refusal is written to an audit log. Install `bubblewrap` on the host; without it plugins refuse to run, and in a default Docker container the kernel usually blocks it. A plugin that declares network domains is refused: filtering egress by domain needs a container backend that is not built. Plugins are not signed or distributed by MediaLedger. Set `ML_PLUGIN_DIR` to a folder of plugin folders to list them on the **Plugins** page. A sample is in `docs/examples/plugin-hello`.

## Plugin signatures and network

`manage.py plugin keygen x` prints a key pair; save the private key to a file and
sign a folder with `manage.py plugin sign FOLDER --key-file FILE`. With
`ML_PLUGIN_KEYS` set to the public key, unsigned or changed plugins do not run,
and an administrator can install a signed zip from an https address on the Plugins
page. A plugin never gets a socket. To read from a host, it declares it in
`permissions.network`, you list it in `ML_PLUGIN_NETWORK` and approve the plugin,
and it answers `{"fetch": [{"url": "https://..."}]}`; the server fetches and runs
it again with the replies in `params["fetched"]`.

## Backups

A job with `encrypt = true` writes `.zip.enc` files using `ML_BACKUP_PASSPHRASE`;
`restore_ledger` opens them. `upload_url` (https WebDAV folder, needs encryption)
with `upload_user` sends each backup away. Old remote copies are not deleted.

Set `ML_BACKUP_DIR` (and optionally `ML_BACKUP_KEEP`, default 7) to write a backup zip every day. Each zip holds one JSONL export per user and, on SQLite, a copy of the database.

For more control set `ML_BACKUP_POLICY` to a TOML file with any number of jobs:

```toml
[[job]]
name = "nightly"
what = ["db", "exports", "vault"]   # database copy, JSONL per user, Markdown vault per user
where = "/mnt/backups/medialedger"
require_mountpoint = true           # refuse to write unless this is a real mount
keep = 14
every_hours = 24
verify = true                       # read the backup back as a restore test
```

Jobs are checked hourly and run when due. Every backup gets a `.sha256` file. A job is only reported ok when its restore test passes: the checksum matches, the zip and each export parse, and the database copy passes SQLite's integrity check and has the ledger tables. Settings > Advanced (administrators) lists the latest runs and has **Back up now** and **Test restore**. A second folder, such as another disk, is built in: `copy_to = "/mnt/offsite"`, with `copy_require_mountpoint` and `copy_keep` as optional keys. The copy is checksum-checked. Anything remote or encrypted is left to your own tool (rsync, restic, rclone).

```bash
docker exec medialedger python manage.py backup --dir /medialedger/db/backups
docker exec medialedger python manage.py restore_ledger /medialedger/db/backups/medialedger-<time>.zip <username>
```

A nightly job compares the classic lists with the ledger and logs any mismatch.

A job can also hold `after = ["rclone", "copy", "{path}", "remote:medialedger"]`, run after the backup passes its restore test (`{path}` and `{name}` are filled in), and `on_failure = ["apprise", "-b", "{name} failed: {detail}", "ntfys://..."]` for a notification. A non-zero `after` marks the run failed, so `/ml/status` shows it. The tools must exist inside the container; MediaLedger does not ship them.

## Rip queue and catch up

The Library page links **Rip queue** (discs you own, not disposed of, that are on none of your servers) and **Catch up** (unseen works released in the last 14 days or due in the next 30, in franchises where you track something).

## What next, parity report and courses

**What next** lists things you want, planned or own and have not started, wanted ones first and then by how you rate their kind. **Parity report** takes a Letterboxd, IMDb or Goodreads CSV or a MyAnimeList XML export and lists the titles you have no record of; nothing is imported or stored. **Courses** (under Read) adds a course by title; log and rate it on its page. Under **Settings > Preferences** you can pick which source search tries first where a medium has more than one.

## Read-only root filesystem

The entrypoint writes only to `db`, `/tmp` and nginx's own folders, so this Compose addition should work (not yet run in a container):

```yaml
    read_only: true
    tmpfs:
      - /tmp
      - /run
      - /var/log/nginx
      - /var/lib/nginx
```

Keep `PUID` and `PGID` at the image's own ids: changing them needs a writable `/etc`.

## Health, upgrades and speed

- `/health/` is the container health check (database, cache, Redis). `/ml/status` is a public JSON summary for monitors: version, pending migrations, and the state of the newest backup (`none`, `ok`, `stale`, `failed`).
- Before an upgrade run `python manage.py upgrade_check --backup`. It runs the backup jobs, then fails if migrations are pending and there is no fresh good backup.
- `python manage.py bench_library --items 20000` builds a synthetic library inside a transaction, times the main reads and rolls everything back. It fails when a target is missed: selection 2 s, JSONL export 15 s, vault export 30 s for 20,000 works. On the development machine it takes 0.5 s, 1.3 s and 2.7 s.
- The sample Compose file drops all Linux capabilities except the five the entrypoint needs and sets a memory and CPU limit. The image idled at about 200 MB under that limit.

## API keys

Scrobblers and scripts authenticate with a key that has only the scopes you chose. Create and revoke keys on **Settings > API keys**. The full scope list, headers and the `apikey` command are in [Koito-compatible API keys](api/koito-compat.md).

## Secrets

Every key in the environment variables page can be given as `NAME_FILE` pointing at a file, which suits Docker secrets. With the UnENVerse vault, `unv exec --entry NAME=VAR:field -- docker compose up -d` injects the keys for one run without writing them anywhere.

## Music

MediaLedger keeps its own listening history. Open **Music** in the sidebar for recent listens and your top artists, tracks and albums over 7 days, 30 days, a year or all time. Click an artist for their page, and use **Rewind** for a year in numbers.

### Scrobbling from Navidrome and other players

MediaLedger speaks the ListenBrainz submit protocol at `/1/`. Create a key in **Settings, API keys** with the `listens:submit` scope, then point the player at it. For Navidrome:

```yaml
ND_LISTENBRAINZ_BASEURL: http://medialedger:8000/1/
```

and paste the key in Navidrome's ListenBrainz settings. Navidrome sends the track length but not how long you actually listened, so a listen from it counts as the full track.

### Importing history

**Music > Import history** (or `python manage.py import_listens USERNAME FILE` for large files) takes a ListenBrainz export, Spotify extended streaming history, a Last.fm recent-tracks JSON, or a Koito database (`koito.db`). For Koito, `python manage.py import_listens USERNAME /path/to/koito.db` also reads Koito's write-ahead log, so the newest listens come along without stopping Koito, as a file or a zip. Spotify plays under 30 seconds are skipped, as Spotify and Last.fm do. The same listen seen twice, within 5 seconds across sources, is stored once with every source kept; importing again changes nothing.

Set `LASTFM_API_KEY` and `LASTFM_USER` to pull new Last.fm scrobbles every hour.

### Adding a listen by hand

Open **Music** and use **Add a listen by hand**: artist, track, optional album, time and length.

### ListenBrainz and Navidrome

Set `LISTENBRAINZ_TOKEN` and every listen submitted to MediaLedger is also sent on to ListenBrainz (best effort, never blocking). With `LISTENBRAINZ_USER` as well, new ListenBrainz listens are pulled every hour. Set `NAVIDROME_URL`, `NAVIDROME_USER` and `NAVIDROME_PASSWORD` to mirror the albums on your server. A Navidrome database (`navidrome.db`) imports like a Koito file and merges with listens already stored, which fills any gap left while a scrobble link was down.

Statistics and the Journal both carry a Music section for the chosen date range.

### Replacing Koito

1. Import the Koito database (above) and the Navidrome database to cover any gap.
2. Point Navidrome's `ND_LISTENBRAINZ_BASEURL` at `http://medialedger:8000/1/` and paste your MediaLedger key in Navidrome.
3. Set `LISTENBRAINZ_TOKEN` to keep your real ListenBrainz profile filled.
4. Keep Koito running until you trust the new path; to roll back, point Navidrome at Koito again.

### Homepage

`GET /api/v1/homepage/summary` with the header `Authorization: Token <your token>` returns flat JSON (listens today and this month, top artist, last listen, games in Backlog, Wishlist and In progress, games owned) for a Homepage `customapi` widget.
