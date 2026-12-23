# Environment Variables

This page outlines the environment variables used in the MediaLedger project.

Provider keys can also be read from files or saved in the admin panel. See
[Provider keys](configuration.md).

## Media Sources

| Name            | Notes                                                                                                                                                                                                                                                 |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `TMDB_API`      | The Movie Database API key for movies and TV shows. A default key is provided.                                                                                                                                                                        |
| `TMDB_NSFW`     | Default to `False`. Set to `True` to include adult content in TV and movie searches.                                                                                                                                                                  |
| `TMDB_LANG`     | TMDB metadata language. Uses a language code in ISO 639-1 (e.g., `en`). Also supports a country code in ISO 3166-1 (e.g., `en-US`). Metadata is cached for a few hours in Redis. You may need to clear the cache to see the new language immediately. |
| `MAL_API`       | MyAnimeList API key for anime and manga. A default key is provided.                                                                                                                                                                                   |
| `MAL_NSFW`      | Default to `False`. Set to `True` to include adult content in anime and manga searches from MyAnimeList.                                                                                                                                              |
| `MU_NSFW`       | Default to `False`. Set to `True` to include adult content in manga searches from MangaUpdates.                                                                                                                                                       |
| `ANILIST_NSFW`  | Default to `False`. Set to `True` to include adult content in anime and manga searches from AniList.                                                                                                                                                  |
| `IGDB_ID`       | IGDB API key for games. A default key is provided, but it's recommended to get your own as it has a low rate limit.                                                                                                                                   |
| `IGDB_SECRET`   | IGDB API secret for games. A default value is provided, but it's recommended to get your own as it has a low rate limit.                                                                                                                              |
| `IGDB_NSFW`     | Default to `False`. Set to `True` to include adult content in game searches.                                                                                                                                                                          |
| `HARDCOVER_API` | Hardcover API key for books. A default key is provided, but it's recommended to get your own as it has a low rate limit. Custom values must include the `Bearer ` prefix.                                                                              |
| `COMICVINE_API` | ComicVine API key for comics. A default key is provided, but it's recommended to get your own as it has a low rate limit.                                                                                                                             |

!!! warning "AniList"

    AniList allows its data to be used in self-hosted instances, but not in instances open to the public. Don't offer AniList as a source on an instance anyone can sign up to.

## Music, servers and games

| Name | Notes |
| ---- | ----- |
| `LASTFM_API_KEY`, `LASTFM_USER` | Pull new Last.fm scrobbles every hour. |
| `LISTENBRAINZ_TOKEN` | Relay every listen submitted to MediaLedger on to ListenBrainz. |
| `LISTENBRAINZ_USER` | With the token, also pull new ListenBrainz listens every hour. |
| `LISTENBRAINZ_URL` | Default `https://api.listenbrainz.org`. |
| `NAVIDROME_URL`, `NAVIDROME_USER`, `NAVIDROME_PASSWORD` | Mirror the albums on a Navidrome server. |
| `JELLYFIN_URL`, `JELLYFIN_API_KEY` | Mirror a Jellyfin server and list its unseen titles as Available. |
| `JELLYFIN_NOW_KEY` | Jellyfin key used to read what is playing and to show posters. |
| `ML_JELLYFIN_USERS`, `ML_NAVIDROME_USERS` | Who is who with several accounts: `server_name:medialedger_name,...`. |
| `ML_STEAM_USERS` | `steamid64:medialedger_name`, to show the Steam game being played. Needs `STEAM_API_KEY`. |
| `ML_JELLYFIN_LISTS` | Default `True`. Set `False` to stop listing server titles as Available. |
| `STEAM_API_KEY` | Steam import and Steam achievements. |
| `STEAMGRIDDB_API_KEY` | Game artwork from SteamGridDB. |
| `ML_LEGENDARY_CMD` | Command for Epic's legendary on this server. Default `legendary`. |
| `ML_NAVIDROME_DB` | Path to Navidrome's `navidrome.db`, mounted read-only. When set, new plays are read from it every 10 minutes. |
| `ML_BACKUP_DIR`, `ML_BACKUP_KEEP` | Folder for daily backups, and how many to keep (default 7). |
| `ML_BACKUP_POLICY` | Path to a TOML file with any number of backup jobs (see Backups in the ledger guide). |
| `ML_PLUGIN_DIR` | Folder of installed plugins, listed on the Plugins page. |
| `ML_PLUGIN_CATALOGUE` | https address of a JSON list (`id`, `name`, `version`, `description`, `url` of a signed zip) shown on the Plugins page. |
| `ML_PLUGIN_SCRATCH` | Folder for plugin scratch directories. Default is the system temp folder. |
| `ML_PLUGIN_KEYS` | Trusted Ed25519 public keys, comma separated. When set, only signed plugins run, and install from URL works. |
| `ML_PLUGIN_NETWORK` | Hosts that plugins may ask the server to fetch from, comma separated. Empty means none. |
| `ML_BACKUP_PASSPHRASE` | Passphrase of encrypted backups. Keep a copy elsewhere: without it they cannot be opened. |
| `ML_BACKUP_UPLOAD_PASSWORD` | Password of the WebDAV user in a backup job's `upload_url`. |
| `PLEX_URL`, `PLEX_TOKEN` | Mirror a Plex library. |
| `EMBY_URL`, `EMBY_API_KEY` | Mirror an Emby library. |
| `AUDIOBOOKSHELF_URL`, `AUDIOBOOKSHELF_TOKEN` | Mirror Audiobookshelf audiobooks. |
| `KOMGA_URL`, `KOMGA_API_KEY` | Mirror Komga series. |
| `OMDB_API_KEY` | Adds an OMDb ratings button on films and shows. |
| `ML_YTDLP_CMD` | A yt-dlp program you installed, to read titles of other video sites. |
| `ML_SAVE_ANALYZER_CMD` | Command that prints a save summary as JSON; the save path is appended. |

## Media Import

See [media-imports](media-imports.md).

## Redis and Django Settings

| Name               | Notes                                                                                                                                                                                                |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `REDIS_URL`        | Default to `redis://localhost:6379`. Set this to your Redis server URL, in the format of `redis://{service}:{port}`. In the Docker Compose examples this is `redis://redis:6379`. If MediaLedger shares a Docker network with another container or service named `redis`, use the MediaLedger Redis container name instead: `redis://medialedger-redis:6379`. |
| `REDIS_PREFIX`     | Optional prefix for Redis keys and channels to enable isolation when sharing a Redis instance across multiple applications. Useful for ACL-based permission control.                                 |
| `SECRET`           | [Secret key](https://docs.djangoproject.com/en/stable/ref/settings/#secret-key) used for cryptographic signing. Should be a random string.                                                           |
| `URLS`             | Shortcut to set both the `CSRF` and `ALLOWED_HOSTS` settings. Comma-separated list of URLs (e.g., `https://medialedger.mydomain.com`).                                                                  |
| `ALLOWED_HOSTS`    | Comma-separated list of host/domain names that this Django site can serve (e.g., `medialedger.mydomain.com`). Default to `*` for all hosts.                                                             |
| `CSRF`             | Comma-separated list of trusted origins for `POST` requests when using reverse proxies (e.g., `https://medialedger.mydomain.com`).                                                                      |
| `REGISTRATION`     | Default to `True`. Set to `False` to disable user registration.                                                                                                                                      |
| `DEBUG`            | Default to `False`. Set to `True` for debugging.                                                                                                                                                     |
| `ADMIN_ENABLED`    | Default to `False`. Set to `True` to enable the Django admin interface.                                                                                                                              |
| `TRACK_TIME`       | Default to `True`. Set to `False` to disable time tracking in MediaLedger.                                                                                                                              |

## User and System Configuration

| Name                            | Notes                                                                                                                                                                 |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PUID`                          | User ID for the app. Default to `1000`.                                                                                                                               |
| `PGID`                          | Group ID for the app. Default to `1000`.                                                                                                                              |
| `TZ`                            | Timezone (e.g., `Europe/Berlin`). Default to `UTC`.                                                                                                                   |
| `WEB_CONCURRENCY`               | Number of web server processes. Default to `1`.                                                                                                                       |
| `SOCIAL_PROVIDERS`              | Comma-separated list of social authentication providers to enable (e.g., `allauth.socialaccount.providers.openid_connect,allauth.socialaccount.providers.github`).    |
| `SOCIALACCOUNT_PROVIDERS`       | JSON configuration for social providers. See the [Docs](social-auth.md) for an OIDC configuration example.                                                            |
| `ACCOUNT_DEFAULT_HTTP_PROTOCOL` | Protocol for social providers. If your `redirect_uri` in OIDC config is `https`, set this to `https`. Default is determined based on your `CSRF` settings.            |
| `ACCOUNT_LOGOUT_REDIRECT_URL`   | Absolute URL to redirect users after logout. Useful for OpenID Connect providers to ensure complete logout from the external authentication provider.                 |
| `SOCIALACCOUNT_ONLY`            | Default to `False`. Set to `True` to disable local authentication when using social authentication only.                                                              |
| `REDIRECT_LOGIN_TO_SSO`         | Default to `False`. Set to `True` to automatically redirect (using JavaScript) to the SSO provider when there's only one available. Useful for single sign-on setups. |
| `YAMTRACK_AUTO_LOGIN_USERNAME`  | Default to `None`, which disables this feature. Specify a username to automatically login with the selected user. The user needs to be existing and active.           |
| `YAMTRACK_INTERNAL_PORT`        | ADVANCED. Port nginx listens on inside the container. Default to `8000`. Only needed when `8000` is already taken, typically when the container shares another service's network namespace (e.g. `network_mode: service:gluetun`). See the example below. |

### Example: sharing a network namespace (e.g. gluetun)

When a container joins another service's network namespace via
`network_mode: service:<name>`, it can no longer publish its own `ports:` — it
must instead listen on a port that is free inside that namespace. Set
`YAMTRACK_INTERNAL_PORT` to change what nginx listens on:

```yaml
services:
  medialedger:
    image: ghcr.io/darthdemono/medialedger
    environment:
      # ... the rest of the MediaLedger variables
      - YAMTRACK_INTERNAL_PORT=9117
    network_mode: service:gluetun
    depends_on:
      - gluetun

  gluetun:
    ports:
      - "9117:9117"
```


## PostgreSQL Environment Variables (MediaLedger Container)

| Name               | Notes                                                                                                                                         |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `DB_HOST`          | The hostname or IP address of the PostgreSQL server, or the directory of its Unix socket. If omitted, SQLite is used as the default database. |
| `DB_PORT`          | The port number on which the PostgreSQL server is listening. Optional; if omitted, the PostgreSQL client's default is used.                   |
| `DB_NAME`          | The name of the database to connect to. Required when using PostgreSQL.                                                                       |
| `DB_USER`          | The username used to authenticate with the PostgreSQL server. Optional; if omitted, the OS user running the process is used.                  |
| `DB_PASSWORD`      | The password for the specified user. Optional; not needed for local Unix socket connections using peer/ident authentication.                  |
| `DB_POOL_MIN_SIZE` | Default to `1`. Minimum number of connections each process keeps open in its connection pool.                                                 |
| `DB_POOL_MAX_SIZE` | Default to `4`. Maximum number of connections each process can open in its connection pool.                                                   |

**Note:** Check the example `docker-compose.postgres.yml` in the root directory of the repo for a PostgreSQL configuration example.

**Connecting via a local Unix socket:** set `DB_HOST` to the directory containing the PostgreSQL socket (e.g. `DB_HOST=/run/postgresql`). `DB_PORT`, `DB_USER`, and `DB_PASSWORD` can be omitted in this setup, in which case the PostgreSQL client defaults are used (port 5432 and the OS user running MediaLedger), so only `DB_NAME` must be set:

```bash
DB_HOST=/run/postgresql
DB_NAME=medialedger
```

### External PostgreSQL database with SSL (MediaLedger Container)

| Name               | Notes                                                                                                                                                                                                                                         |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DB_SSL_MODE`      | Determines whether or with what priority a secure SSL TCP/IP connection will be negotiated with the server. See [the official documentation](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNECT-SSLMODE).               |
| `DB_SSL_CERT_MODE` | Determines whether a client certificate may be sent to the server, and whether the server is required to request one. See [the official documentation](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNECT-SSLCERTMODE). |

## Docker Secrets Support

MediaLedger supports reading sensitive configuration values from Docker secrets files. The following environment variables can alternatively be provided as secrets:

| Environment Variable      | Secret File Equivalent         |
| ------------------------- | ------------------------------ |
| `SECRET`                  | `SECRET_FILE`                  |
| `DB_NAME`                 | `DB_NAME_FILE`                 |
| `DB_USER`                 | `DB_USER_FILE`                 |
| `DB_PASSWORD`             | `DB_PASSWORD_FILE`             |
| `TMDB_API`                | `TMDB_API_FILE`                |
| `MAL_API`                 | `MAL_API_FILE`                 |
| `IGDB_ID`                 | `IGDB_ID_FILE`                 |
| `IGDB_SECRET`             | `IGDB_SECRET_FILE`             |
| `HARDCOVER_API`           | `HARDCOVER_API_FILE`           |
| `COMICVINE_API`           | `COMICVINE_API_FILE`           |
| `TRAKT_API`               | `TRAKT_API_FILE`               |
| `SIMKL_ID`                | `SIMKL_ID_FILE`                |
| `SIMKL_SECRET`            | `SIMKL_SECRET_FILE`            |
| `SOCIALACCOUNT_PROVIDERS` | `SOCIALACCOUNT_PROVIDERS_FILE` |

## Host under subpath

| Name       | Notes                                                                                                                  |
| ---------- | ---------------------------------------------------------------------------------------------------------------------- |
| `BASE_URL` | To host MediaLedger under a subpath like `https://example.com/medialedger`, set this to `/medialedger`, without trailing slash. |

## Self-signed certificates

| Name                 | Notes                                                                                                                                                                                                                                                                 |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `REQUESTS_CA_BUNDLE` | Path to a custom CA certificate bundle file for SSL verification. Useful for self-hosted authentication providers with self-signed certificates (e.g., `/etc/ssl/certs/ca-certificates.crt`). This requires the CA certificate to be present in the host's CA bundle. |

## Sonarr, Radarr and Seerr (optional)

| Name | Notes |
| --- | --- |
| `RADARR_URL`, `RADARR_API_KEY` | Shows on a movie page whether it is on the server, downloading, monitored or missing. Read only. |
| `SONARR_URL`, `SONARR_API_KEY` | The same for a show, with the episode count. Read only. |
| `SEERR_URL`, `SEERR_API_KEY` | Adds a Request button for administrators. |

## Cover cache

`POSTER_CACHE_MB=500` keeps local copies of cover art under `db/posters` and drops the longest unused ones past the limit. Off (0) by default.

## One container

Set `REDIS_URL=` (empty) to run without Redis: the cache is kept on disk next to the database. See `docker-compose.single.yml`.
