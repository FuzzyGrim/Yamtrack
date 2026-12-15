<img src="docs/assets/logo.png" width="150" align="right" alt="MediaLedger logo" />

# MediaLedger <a href="https://scorecard.dev/viewer/?uri=github.com/darthdemono/MediaLedger"><img src="https://img.shields.io/ossf-scorecard/github.com/darthdemono/MediaLedger?style=for-the-badge&amp;labelColor=323330&amp;logoColor=white&amp;logo=openssf&amp;label=Scorecard%20%28out%20of%2010%29" alt="OpenSSF Scorecard"></a>

<p align="center">
  <a href="https://github.com/darthdemono/MediaLedger/actions/workflows/app-tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/darthdemono/MediaLedger/app-tests.yml?branch=main&amp;style=for-the-badge&amp;labelColor=323330&amp;logoColor=white&amp;logo=github&amp;label=Build%20and%20tests" alt="Build%20and%20tests"></a>
  <a href="https://github.com/darthdemono/MediaLedger/actions/workflows/lint.yml"><img src="https://img.shields.io/github/actions/workflow/status/darthdemono/MediaLedger/lint.yml?branch=main&amp;style=for-the-badge&amp;labelColor=323330&amp;logoColor=white&amp;logo=github&amp;label=Lint" alt="Lint"></a>
  <a href="https://github.com/darthdemono/MediaLedger/actions/workflows/codeql.yml"><img src="https://img.shields.io/github/actions/workflow/status/darthdemono/MediaLedger/codeql.yml?branch=main&amp;style=for-the-badge&amp;labelColor=323330&amp;logoColor=white&amp;logo=github&amp;label=CodeQL%20code%20scanning" alt="CodeQL%20code%20scanning"></a>
  <a href="https://github.com/darthdemono/MediaLedger/releases/latest"><img src="https://img.shields.io/github/v/release/darthdemono/MediaLedger?display_name=tag&amp;style=for-the-badge&amp;labelColor=323330&amp;logoColor=white&amp;logo=github&amp;label=Latest%20release" alt="Latest release"></a>
  <a href="https://github.com/darthdemono/MediaLedger/pkgs/container/medialedger"><img src="https://img.shields.io/badge/-ghcr.io%2Fdarthdemono%2Fmedialedger-%23323330.svg?style=for-the-badge&amp;logoColor=white&amp;logo=docker" alt="Container image on GHCR"></a>
  <a href="https://github.com/darthdemono/MediaLedger/pkgs/container/medialedger"><img src="https://img.shields.io/endpoint?url=https%3A%2F%2Fmedialedger.darthdemono.com%2Fbadges%2Fdownloads.json&amp;style=for-the-badge&amp;labelColor=323330&amp;logoColor=white&amp;logo=docker" alt="Image downloads"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/-Python-%23323330.svg?style=for-the-badge&logoColor=white&logo=python" alt="Python">
  <img src="https://img.shields.io/badge/-Django-%23323330.svg?style=for-the-badge&logoColor=white&logo=django" alt="Django">
  <img src="https://img.shields.io/badge/-Docker-%23323330.svg?style=for-the-badge&logoColor=white&logo=docker" alt="Docker">
  <img src="https://img.shields.io/badge/-SQLite%20%7C%20PostgreSQL-%23323330.svg?style=for-the-badge&logoColor=white&logo=postgresql" alt="SQLite or PostgreSQL">
  <a href="LICENSE"><img src="https://img.shields.io/badge/-AGPL--3.0-%23323330.svg?style=for-the-badge&logoColor=white&logo=gnu" alt="Licence: AGPL-3.0"></a>
  <a href="https://medialedger.darthdemono.com/"><img src="https://img.shields.io/badge/-Docs-%23323330.svg?style=for-the-badge&logoColor=white&logo=readthedocs" alt="Documentation"></a>
</p>

**One self-hosted tracker for everything you watch, play, read and listen to: movies, shows, anime, games, books, comics, board games and music in a single journal, with ratings, reviews, progress, links between works and a listen history.** Movies, shows, anime, games, books, comics and music in one place: what you finished, what you thought of it and how it connects to other things, with no account anywhere else. Ownership and availability are tracked too, but as extras beside the ledger, not instead of it.

It supports

- movies, TV shows, anime, manga, games, books, comics and board games, with status, score, progress, repeats, dates and notes
- entries where every viewing, play or read is its own record, with half-star ratings and Markdown reviews that can hide spoilers
- **game statuses beyond Planning**: Backlog (owned, not started) and Wishlist
- **your own listening history**: a ListenBrainz-compatible endpoint for Navidrome, imports from ListenBrainz, Spotify, Last.fm and Koito, artist pages and a yearly Rewind
- **ownership kept apart from availability**: a game you bought on a store, a film on your Jellyfin server and a title in a subscription are three different things
- Steam imports that record what you own without filling your Planning list with games you never started
- links between works: prequels, sequels, TMDB collections and Wikidata franchises, with the source of each link kept
- per-season and per-episode tracking for TV, custom entries and personal lists
- a release calendar with an iCalendar feed, and release notifications through Apprise
- several users, password login, OIDC and social sign-in, and API tokens
- Jellyfin, Plex and Emby integration, and imports from Trakt, Simkl, MyAnimeList, AniList, Kitsu, IMDb and Goodreads
- ownership from store libraries (Steam, Epic, or any CSV or JSON list), physical copies, and a tool to merge duplicate titles
- exact JSONL export and import, readable Markdown export, and daily backups you can restore
- SQLite or PostgreSQL, one container plus Redis, about 150 MiB of memory when idle

**[Documentation](https://medialedger.darthdemono.com/)** · **[Your ledger](https://medialedger.darthdemono.com/ledger/)** · **[Setup](https://medialedger.darthdemono.com/setup/)** · **[Code reference](https://medialedger.darthdemono.com/reference/)** · **[Changelog](CHANGELOG.md)**

## Installation

The image is published for `linux/amd64` and `linux/arm64`. Save the compose file and start it:

```sh
curl -O https://raw.githubusercontent.com/darthdemono/MediaLedger/main/docker-compose.yml
# set SECRET to a long random value, and TZ to your time zone
docker compose up -d
```

Open <http://localhost:8000>, create an account, and the first user can add media. Or with Docker alone (it needs a Redis server):

```sh
docker run -d --name medialedger -p 8000:8000 -v ./db:/medialedger/db \
  -e SECRET=change-me -e REDIS_URL=redis://redis-host:6379 \
  ghcr.io/darthdemono/medialedger:0.10.0
```

Every image is signed with Sigstore and carries build provenance. Check it with

```sh
cosign verify ghcr.io/darthdemono/medialedger:0.10.0 \
  --certificate-identity-regexp 'https://github.com/darthdemono/MediaLedger/.github/workflows/docker-image.yml@refs/tags/v.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Settings are environment variables, described in [docs/env-variables.md](docs/env-variables.md). The ones for the ledger are

| Variable | Effect |
|---|---|
| `ML_BACKUP_DIR` | Write a backup zip there every day; `ML_BACKUP_KEEP` sets how many to keep (7) |
| `JELLYFIN_URL`, `JELLYFIN_API_KEY` | Mirror a Jellyfin server as availability every six hours |
| `ML_STEAM_OWNERSHIP` | Record Steam games as owned and keep never-played ones out of Planning (default on) |

## Screenshots

![A title page with ownership, review, log, relations and details](Screenshots/item.png)

| ![Music: top artists, tracks and albums](Screenshots/music.png) | ![Games with Backlog and Wishlist statuses](Screenshots/games.png) |
|---|---|
| ![The game library under Settings](Screenshots/library.png) | ![Export, import and sync](Screenshots/data.png) |

![The sign-in page](Screenshots/login.png)

## Planned

Not built yet, in rough order:

- a native listening history with ListenBrainz-compatible submission, to replace a separate scrobble server
- anime handled as show, season and episode with an ID crosswalk between MyAnimeList, AniList and TMDB
- books, comics, albums, podcasts and courses in the ledger, not only movies, shows and games
- a Letterboxd-style theme and a first-run walkthrough
- imports straight into the catalog from TMDB and TVDB, and richer lists and search
- GOG and Amazon library importers, and a Navidrome mirror once music lands
- a re-importable round trip for the classic lists, and one-click restore from the web page

## Develop

```sh
uv sync --locked
uv run ruff check src && uv run ruff format --check src
uv run src/manage.py test app users integrations lists events api catalog ledger ownership relations --parallel
```

The code reference is generated with Doxygen (`doxygen Doxyfile`) and published with the guide. See [CONTRIBUTING.md](CONTRIBUTING.md), and [docs/project/best-practices.md](docs/project/best-practices.md) for the quality and security practices and where each is met. The few upstream files this project edits are listed in [docs/project/fork-patches.md](docs/project/fork-patches.md).

## Security

Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md). Please do not open a public issue for a security problem.

## Licence

[AGPL-3.0](LICENSE). Attribution for the code this project builds on is in [NOTICE](NOTICE).
