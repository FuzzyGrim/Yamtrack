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

MediaLedger is a self-hosted journal for films, shows, anime, manga, games, books, comics, board games and music. It keeps what you finished, what you thought of it and where you can find it again, on your own machine.

**[Documentation](https://medialedger.darthdemono.com/)** · **[Recommended stack](https://medialedger.darthdemono.com/stack/)** · **[Connections](https://medialedger.darthdemono.com/connections/)** · **[Changelog](CHANGELOG.md)**

![Home with what is playing now and recent activity](docs/assets/screenshots/home.webp)

## Screenshots

The account in these is a demo account. The covers come from the public sources, and the comments are real public reviews from Steam, TMDB and AniList, quoted with their handles.

| ![A film page with art, scores and a comment](docs/assets/screenshots/title.webp) | ![A game page with platforms and the store it is held on](docs/assets/screenshots/game.webp) |
|---|---|
| ![The game library](docs/assets/screenshots/library-games.webp) | ![The anime list](docs/assets/screenshots/library-anime.webp) |
| ![Music statistics](docs/assets/screenshots/music.webp) | ![Albums with ratings](docs/assets/screenshots/albums.webp) |
| ![The journal](docs/assets/screenshots/journal.webp) | ![A public profile](docs/assets/screenshots/public.webp) |
| ![Import sources](docs/assets/screenshots/import.webp) | ![Connections and what each source has sent](docs/assets/screenshots/connections.webp) |

<p align="center">
  <img src="docs/assets/screenshots/mobile-home.webp" width="260" alt="Home on a phone">
  <img src="docs/assets/screenshots/mobile-title.webp" width="260" alt="A film page on a phone">
</p>

## What it does

- Status, score, progress, repeats, dates and notes for every kind of title, with each viewing, play or read kept as its own entry
- Half-star ratings and Markdown reviews that can hide spoilers
- Your own listening history, fed by a ListenBrainz or Last.fm style endpoint, with artist, album and song pages and a yearly Rewind
- A playing now card for music, video and games
- Ownership kept apart from availability: a game bought on a store, a film on your Jellyfin server and a title in a subscription are three different things
- Per-season and per-episode tracking, links between works, a release calendar and notifications
- Several users, OIDC and social sign-in, scoped API keys and public profiles you can trim
- Imports you can preview and undo, exact JSONL and readable Markdown export, daily backups

## Recommended stack

| Part | What it does here |
|---|---|
| Docker | Runs MediaLedger and Redis |
| Navidrome | Holds the music and sends every play in |
| Jellyfin | Holds films and shows, shows what is playing and reports what you finished |
| Lumae | The phone music player. It can read history over the Koito API, not yet tried with the app itself |
| Heroic Games Launcher | Runs the games on Linux. A small watcher reports them for live playtime |

How to set each one up: [Recommended stack](docs/stack.md).

## Connections

MyAnimeList, IMDb, Last.fm, ListenBrainz, Trakt, Simkl, AniList, Steam and more. What can be imported, what is pulled on a schedule and what is written back differs per service, so there is [one table for all of it](docs/connections.md).

## Quick start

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
  ghcr.io/darthdemono/medialedger:0.11.0
```

Every image is signed with Sigstore and carries build provenance. Check it with

```sh
cosign verify ghcr.io/darthdemono/medialedger:0.11.0 \
  --certificate-identity-regexp 'https://github.com/darthdemono/MediaLedger/.github/workflows/docker-image.yml@refs/tags/v.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Settings are environment variables, described in [docs/env-variables.md](docs/env-variables.md). The ones for the ledger are

| Variable | Effect |
|---|---|
| `ML_BACKUP_DIR` | Write a backup zip there every day; `ML_BACKUP_KEEP` sets how many to keep (7) |
| `JELLYFIN_URL`, `JELLYFIN_API_KEY` | Mirror a Jellyfin server as availability every six hours |
| `ML_STEAM_OWNERSHIP` | Record Steam games as owned and keep never-played ones out of Planning (default on) |

## Develop

```sh
uv sync --locked
uv run ruff check src && uv run ruff format --check src
uv run src/manage.py test app users integrations lists events api catalog ledger ownership relations listens gameplay social sports plugins webapi apikeys config --parallel
```

The code reference is generated with Doxygen (`doxygen Doxyfile`) and published with the guide. See [CONTRIBUTING.md](CONTRIBUTING.md), and [docs/project/best-practices.md](docs/project/best-practices.md) for the quality and security practices and where each is met. The few upstream files this project edits are listed in [docs/project/fork-patches.md](docs/project/fork-patches.md).

## Security

Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md). Please do not open a public issue for a security problem.

## Licence

[AGPL-3.0](LICENSE). Attribution for the code this project builds on is in [NOTICE](NOTICE).
