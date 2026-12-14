# Your ledger

The ledger has no page of its own in the sidebar: **Music** sits in the same group as the media types (address `/<username>/music`, like `/<username>/game`), and **Game library** and **Your data** live under Settings. They sit beside the classic lists and read from the same data.

## Entries

Open a title page and use **Log** to add a viewing, play or read with a date, a rating (0.5 to 5 stars) and a short note. The overall rating follows your latest entry until you set it by hand.

## Game statuses

Besides Planning, In progress, Completed, Paused and Dropped, every list has two more statuses:

- **Backlog**: you own it and have not started it.
- **Wishlist**: you do not own it yet.

Importing a store library puts games on the Games list as Backlog, never Planning. A game you already track keeps the status it has.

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

Works can be linked as prequel, sequel, adaptation and similar. A weekly job adds TMDB collections and Wikidata series automatically and keeps the source of every link.

## Your data

- **Export JSONL** is exact. Importing it into an empty instance rebuilds the same data, and importing it twice changes nothing.
- **Export Markdown** gives one readable file per title with your rating, tags and review.
- **Sync with your lists** copies what you track in the classic lists into the ledger. It runs every hour as well.

## Backups

Set `ML_BACKUP_DIR` (and optionally `ML_BACKUP_KEEP`, default 7) to write a backup zip every day. Each zip holds one JSONL export per user and, on SQLite, a copy of the database.

```bash
docker exec medialedger python manage.py backup --dir /medialedger/db/backups
docker exec medialedger python manage.py restore_ledger /medialedger/db/backups/medialedger-<time>.zip <username>
```

A nightly job compares the classic lists with the ledger and logs any mismatch.

## Music

MediaLedger keeps its own listening history. Open **Music** in the sidebar for recent listens and your top artists, tracks and albums over 7 days, 30 days, a year or all time. Click an artist for their page, and use **Rewind** for a year in numbers.

### Scrobbling from Navidrome and other players

MediaLedger speaks the ListenBrainz submit protocol at `/1/`. Create an API token in Settings, Account, then point the player at it. For Navidrome:

```yaml
ND_LISTENBRAINZ_BASEURL: http://medialedger:8000/1/
```

and paste the token in Navidrome's ListenBrainz settings. Navidrome sends the track length but not how long you actually listened, so a listen from it counts as the full track.

### Importing history

**Music > Import history** (or `python manage.py import_listens USERNAME FILE` for large files) takes a ListenBrainz export, Spotify extended streaming history, a Last.fm recent-tracks JSON, or a Koito database (`koito.db`). For Koito, `python manage.py import_listens USERNAME /path/to/koito.db` also reads Koito's write-ahead log, so the newest listens come along without stopping Koito, as a file or a zip. Spotify plays under 30 seconds are skipped, as Spotify and Last.fm do. The same listen seen twice, within 5 seconds across sources, is stored once with every source kept; importing again changes nothing.

Set `LASTFM_API_KEY` and `LASTFM_USER` to pull new Last.fm scrobbles every hour.

### Homepage

`GET /api/v1/homepage/summary` with the header `Authorization: Token <your token>` returns flat JSON (listens today and this month, top artist, last listen, games in Backlog, Wishlist and In progress, games owned) for a Homepage `customapi` widget.
