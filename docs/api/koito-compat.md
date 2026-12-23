# Koito-compatible API keys

MediaLedger accepts ListenBrainz-style submissions from scrobblers. Keys are now scoped and stored hashed.

## Keys

Create a key on **Settings > API keys** (the secret is shown once), or from the shell:

```
python src/manage.py apikey create --user NAME --name laptop --scope listens:submit,listens:read --expires 90d --json
python src/manage.py apikey list --json
python src/manage.py apikey revoke KEY_ID --json
python src/manage.py apikey rotate KEY_ID --json
```

A key looks like `mlk_<8 hex>_<32 url-safe chars>`. Only a sha256 of the secret is stored.

## Scopes

`listens:submit`, `listens:read`, `library:read`, `library:write`, `profile:read`, `keys:manage`. A new key gets `listens:submit` and `listens:read`. Legacy user tokens keep working with every scope except `keys:manage`.

A missing scope returns 403 with `{"error": "missing scope", "scope": "..."}`.

## Headers

`Authorization: Token <key>`, `Authorization: Bearer <key>` or `X-API-Key: <key>`.

## Endpoints

| Method | Path | Scope |
|---|---|---|
| GET | `/apis/web/v1/user` | `profile:read` (who the key belongs to, its scopes and expiry) |
| GET | `/apis/web/v1/user/apikeys` | `keys:manage` (no secrets) |
| POST | `/apis/web/v1/user/apikeys` | `keys:manage` (201, secret returned once) |
| DELETE | `/apis/web/v1/user/apikeys/{id}` | `keys:manage` (204, revokes) |

A logged-in session passes any scope; its unsafe requests need the usual CSRF token.

## Check a key with unv

```
unv exec --entry MEDIALEDGER_API_KEY -- curl -H "Authorization: Token $MEDIALEDGER_API_KEY" https://HOST/apis/web/v1/user
```

## Web API (`/apis/web/v1/`)

Koito's routes for web clients. No credentials give 401, a missing scope 403, and a session login passes any scope. Other users' data never appears. Bodies are JSON or form fields.

| Method | Path | Scope |
|---|---|---|
| GET | `config, health` | none |
| POST | `login, logout` | none (normal CSRF check, so scripts use a key) |
| GET | `listens, listen-activity, first-activity, now-playing, stats, summary, export` | `listens:read` |
| GET | `top/tracks, top/albums, top/artists` | `listens:read` |
| GET | `search` | `library:read` |
| GET | `artist/{id}, album/{id}, track/{id}, and their /aliases, /interest` | `listens:read` |
| GET | `album/{id}/artists, track/{id}/artists` | `listens:read` |
| DELETE | `artist/{id}, album/{id}, track/{id}` | `library:write` |
| PATCH | `artist/{id}, album/{id}, track/{id}` (mbid; albums also is_various_artists) | `library:write` |
| POST, DELETE | `{artist,album,track}/{id}/aliases` (alias) | `library:write` |
| PATCH | `{artist,album,track}/{id}/aliases/primary` (alias) | `library:write` |
| POST | `{artist,album,track}/{id}/merge` (merge_from_id, replace_image) | `library:write` |
| PATCH | `{artist,album}/{id}/image` (image_url only; uploads answer 400) | `library:write` |
| PATCH | `album/{id}/artists/{artist_id}, track/{id}/artists/{artist_id}` (is_primary) | `library:write` |
| POST | `track/{id}/artists` (artist_ids) | `library:write` |
| DELETE | `track/{id}/artists/{artist_id}` | `library:write` |
| POST | `listens` (track_id, unix, client) | `library:write` |
| DELETE | `listens?track_id=&unix=` | `library:write` |
| GET | `user` | `profile:read` |
| PATCH | `user` (username, password) | `keys:manage` |
| GET, POST | `user/apikeys` | `keys:manage` |
| PATCH, DELETE | `user/apikeys/{id}` (label) | `keys:manage` |
| DELETE | `data` | `keys:manage` |

Outside that prefix: `GET /image/{uuid}/{filename}` (anonymous, signed id) and the ListenBrainz routes `/apis/listenbrainz/1/submit-listens` and `validate-token`.

Lists take `page`, `limit` (default 100, over 500 falls back to 100), `from`/`to`, `year`/`month`/`week`, `period` and `tz`.

### Editing

A rename changes the shown name and keeps the matching key, so later scrobbles under either name land on the same row. Merged rows keep matching too. Deleting an artist, album or track marks its listens deleted. `DELETE /data` removes only your listens, tracks, albums and artists, with their commentary.
