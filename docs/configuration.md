# Provider keys

MediaLedger talks to outside providers with API keys. There are three ways to set them.

## Environment

Set the variable itself, or the same name with `_FILE` for a secret file.

```yaml
environment:
  - TMDB_API=your-key
  - STEAM_API_KEY_FILE=/run/secrets/steam_api_key
```

A `_FILE` value is an absolute path, or a file name under `/run/secrets/`. Surrounding
whitespace is removed. The file is read at start, so restart after changing it.

## Admin panel

An admin (superuser) can open **Settings, Integrations, Provider API keys** and save a key.

- Saved keys are encrypted in the database with a key derived from `SECRET`. Set your own
  `SECRET`; if you change it, save the panel keys again.
- A saved key is never sent back to the browser. The page shows only whether it is set and
  where it comes from.
- The environment wins. A key set there cannot be changed in the panel.
- Changes apply at once to pages and background jobs, with no restart. A sync that needs the
  new key is scheduled within a minute.

## UnENVerse vault

Optional. Keys can be read from an [UnENVerse](https://github.com/darthdemono/UnENVerse) vault
server. The order is: environment, admin panel, vault, built-in default.

| Variable | Meaning |
| -------- | ------- |
| `UNV_URL` | Server address, for example `http://unv:8743` |
| `UNV_TOKEN_FILE` | Mounted file holding the user token (absolute, or a name under `/run/secrets/`) |
| `UNV_PROJECT` | Vault project the keys are in |
| `UNV_ENTRIES` | Comma-separated `VARIABLE=Provider[:field]` list; the field defaults to `api_key` |

```yaml
environment:
  - UNV_URL=http://unv:8743
  - UNV_TOKEN_FILE=unv_token
  - UNV_PROJECT=medialedger
  - UNV_ENTRIES=TMDB_API=Tmdb,IGDB_ID=Twitch:client_id,IGDB_SECRET=Twitch:api_secret
secrets:
  - unv_token
```

- `field` is an entry field such as `api_key` or `api_secret`, or the name of an extra variable.
- Only listed entries are used and bundles are ignored. Each provider name must match one entry
  in the project. The server returns those entries whole, so keep the project to single-purpose
  entries.
- Use a dedicated read-only user limited to that project. The token is read from the file only.
- Values stay in memory and are read again every five minutes. If the server is unreachable or
  locked, or the token is revoked, the vault keys drop out and the other sources still apply.
- `https` is required, except for loopback and private addresses and host names without a dot
  (container names). `UNV_ALLOW_HTTP=1` overrides this.

## Keys

| Variable | Provider |
| -------- | -------- |
| `TMDB_API` | The Movie Database |
| `TVDB_API` | TVDB |
| `MAL_API` | MyAnimeList |
| `IGDB_ID`, `IGDB_SECRET` | IGDB |
| `BGG_API_TOKEN` | BoardGameGeek |
| `HARDCOVER_API` | Hardcover (the panel adds the `Bearer ` prefix for you) |
| `COMICVINE_API` | ComicVine |
| `STEAM_API_KEY` | Steam |
| `STEAMGRIDDB_API_KEY` | SteamGridDB |
| `TRAKT_API`, `TRAKT_API_SECRET` | Trakt |
| `ANILIST_ID`, `ANILIST_SECRET` | AniList |
| `SIMKL_ID`, `SIMKL_SECRET` | Simkl |
| `LASTFM_API_KEY` | Last.fm |
| `LISTENBRAINZ_TOKEN` | ListenBrainz |
| `NAVIDROME_API_KEY`, `NAVIDROME_PASSWORD` | Navidrome |
| `JELLYFIN_API_KEY`, `JELLYFIN_NOW_KEY` | Jellyfin |

Server addresses and user names are set in the environment only. See
[Environment Variables](env-variables.md).
