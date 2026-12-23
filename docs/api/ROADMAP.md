# REST API roadmap

Every user-facing feature and its place in the REST API. Paths are under `/api/v1`.
Webhooks, the ListenBrainz endpoints (`/1/`) and the Koito web API (`/apis/web/v1/`)
are separate, compatibility APIs.

## In the API

| Feature | App | Endpoints |
| --- | --- | --- |
| Media: list, detail, create, edit, delete (all types, seasons, episodes) | app | GET/POST/PATCH/DELETE /media/… |
| Watch history, change history, sync, recommendations, list membership | app | /media/…/history, changes_history, sync, lists |
| Provider search | app | GET /search/{media_type}/ |
| Statistics | app | GET /statistics/ |
| Calendar and reload | events | GET /calendar/, POST /calendar/update/ |
| Custom lists and items | lists | GET/POST/PATCH/DELETE /lists/… |
| Listens, music stats, top artists/albums/tracks (new) | listens | GET /listens/, /music/stats/, /music/top/{kind}/ |
| Entitlements, possessions, availability (new) | ownership | GET /library/{entitlements,possessions,availability}/ |
| Works: search, detail, log, rating, diary (new) | catalog, ledger | GET /works/, /works/{id}/, POST /works/{id}/log/, PUT /works/{id}/rating/, GET /diary/ |
| Wants, copies, rip queue, catch-up, videos (new) | social, ownership, ledger | /wants/, /library/possessions/, /rip-queue/, /catch-up/, /videos/ |
| Sports events, exports, plugins (new) | sports, integrations, plugins | /sports/events/, /exports/{name}/, /plugins/ |
| Work relations, franchises (new) | relations | GET /works/{id}/relations/, /franchises/, /franchises/{id}/ |

## Also in the API

| Feature | Endpoints |
| --- | --- |
| Entitlements: add, edit, dispose (`status`), hide, delete | POST /library/entitlements/, PATCH/DELETE /library/entitlements/{id}/ |
| Listens: add, edit, delete | POST /listens/, PATCH/DELETE /listens/{id}/ |
| Artist, album and song detail, aliases, merge | GET/PATCH /music/{artists,albums,tracks}/{id}/ |
| Now playing | GET /now-playing/ |
| Takes, notes, lyrics | /music/takes/, /music/notes/, /music/tracks/{id}/lyrics/ |
| Music journal, rewind, connections | /music/journal/{day}/, /music/rewind/{year}/, /music/connections/ |
| Game runs, modes, ranks, trackers, art, records | /works/{id}/{runs,modes,ranks,trackers,art}/, /games/{item_id}/records/ |
| Relation review and edits, franchise nesting | /relations/, PATCH /relations/{id}/, PATCH /franchises/{id}/ |
| Sports attendance and follows | /sports/events/{id}/attendance/, /sports/follows/ |
| Friends, plans, comments | /friends/, /plans/…, /works/{id}/comments/ |
| Duplicates, journal | /duplicates/, /journal/ |
| Public profiles and shared entries | /users/{username}/, /users/{username}/{library,shared}/ |
| Imports, exports (now also vault and markdown), backup | POST /imports/{source}/, /exports/{name}/, POST /backup/ |
| Preferences, notification addresses, photo | /me/, /me/avatar/ |

API key management stays outside `/api/v1`.

## Scopes

| Data | Read | Write |
| --- | --- | --- |
| Media, lists, library, relations, calendar, statistics, search | `library:read` | `library:write` |
| Listens and music | `listens:read` | `listens:submit` adds listens; editing, deleting, takes and notes need `library:write` |

`health` and `info` are public. Legacy user tokens hold every scope but `keys:manage`.

## Adding an endpoint

1. Subclass `LibraryView` or `ListensView` (`api/scopes.py`). The scope check comes with it.
2. For a paginated list use `page_schema` and `page_response` (`api/views/pages.py`),
   with a serializer in `api/serializers_read.py`. Always filter by `request.user`.
3. Add the route to `api/urls.py`, with a trailing `/?$`.
4. Run `python src/manage.py generate_openapi`.
5. `api/tests/test_routes.py` fails if a route is not in `openapi.yaml` or has no scope.
