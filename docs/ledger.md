# Your ledger

The pages under **Diary**, **Library** and **Your data** in the sidebar are the ledger. They sit beside the classic lists and read from the same data.

## Diary

Each viewing, play or read is one entry. Open a title and use **Log** to add one with a date, a rating (0.5 to 5 stars) and a short note. The overall rating follows your latest entry until you set it by hand on the title page.

The diary page groups entries by month and can be filtered by kind and year.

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

The **Library** page lists entitlements and can show only games you own but have never played, or only what you have through a subscription.

Set `JELLYFIN_URL` and `JELLYFIN_API_KEY` to mirror a Jellyfin server every six hours (titles are matched by their TMDB id). The Steam import records ownership and no longer adds never-played games to Planning; set `ML_STEAM_OWNERSHIP=False` for the old behaviour.

## Relations

Works can be linked as prequel, sequel, adaptation and similar. A weekly job adds TMDB collections and Wikidata series automatically and keeps the source of every link.

## Your data

- **Export JSONL** is exact. Importing it into an empty instance rebuilds the same data, and importing it twice changes nothing.
- **Export Markdown** gives one readable file per title with your rating, tags and review.
- **Sync diary** copies what you track in the classic lists into the diary. It runs every hour as well.

## Backups

Set `ML_BACKUP_DIR` (and optionally `ML_BACKUP_KEEP`, default 7) to write a backup zip every day. Each zip holds one JSONL export per user and, on SQLite, a copy of the database.

```bash
docker exec medialedger python manage.py backup --dir /medialedger/db/backups
docker exec medialedger python manage.py restore_ledger /medialedger/db/backups/medialedger-<time>.zip <username>
```

A nightly job compares the classic lists with the diary and logs any mismatch.
