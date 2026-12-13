# Architecture

## Shape

One container runs nginx, gunicorn and a supervisor. A Redis container provides the cache. Data lives in SQLite (default) or PostgreSQL. Background jobs run as threads inside the web process on a fixed schedule; there is no separate worker.

```
browser, scripts, players ──HTTP──> nginx ──> gunicorn (Django) ──> SQLite or PostgreSQL
                                                  │                    
                                                  ├──> Redis (cache)
                                                  └──> providers (TMDB, IGDB, MAL, Steam, Jellyfin, Last.fm ...)
```

## Actors

| Actor | How it talks to MediaLedger |
|---|---|
| You, in a browser | Web pages, password or OIDC or social login, session cookie |
| Scripts and tools | REST API under `/api/v1/` with your API token ([API reference](../api/api.md), `openapi.yaml`) |
| Players such as Navidrome | ListenBrainz-compatible `POST /1/submit-listens` and `GET /1/validate-token` with your token |
| Media servers | Webhooks from Jellyfin, Plex and Emby; a periodic Jellyfin library read |
| Calendar apps | An iCalendar feed addressed by a per-user token |
| Providers | MediaLedger calls them for metadata and your libraries; they never call it |
| The operator | `manage.py` commands (backup, restore, import of listens), environment variables |

## Code layout (`src/`)

| App | Responsibility |
|---|---|
| `app`, `events`, `lists`, `users`, `integrations`, `api` | The classic trackers, calendar, lists, accounts, imports and the REST API (inherited from Yamtrack) |
| `catalog` | Works, editions, parts, external ids and the title normaliser used to match and merge |
| `ledger` | Entries, ratings, progress, JSONL and Markdown export and import, backups, the sync from the classic lists |
| `ownership` | Entitlements, physical copies, availability, store library import |
| `relations` | Franchises and links between works |
| `listens` | The listen ledger, the ListenBrainz-compatible endpoint, history importers, music pages |
| `config` | Settings, URL routing, the in-process job runner |

## Data flow in short

The classic lists stay the source of truth for what you track. The ledger copies them every hour (and on demand) into works, entries and progress, and adds what the classic lists cannot hold: ownership, physical copies, relations and listens. Imports write to the classic lists first and the ledger follows. Listens are appended through the endpoint or an importer and de-duplicated by song and time within five seconds.

## External interfaces

- Web pages and forms (session login, CSRF protection).
- REST API at `/api/v1/`, described by [`openapi.yaml`](https://github.com/darthdemono/MediaLedger/blob/main/openapi.yaml).
- `GET /1/validate-token`, `POST /1/submit-listens` (token in the `Authorization: Token` header).
- `GET /api/v1/homepage/summary` (same token).
- Export and import files: JSONL, Markdown zip, ListenBrainz, Spotify and Last.fm history.
- Command line: `manage.py backup`, `restore_ledger`, `import_listens`.
- Environment variables, listed in [environment variables](../env-variables.md).

The code reference generated from the source is at [medialedger.darthdemono.com/reference](https://medialedger.darthdemono.com/reference/).
