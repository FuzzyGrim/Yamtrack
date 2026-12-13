# MediaLedger

[![App Tests](https://github.com/darthdemono/MediaLedger/actions/workflows/app-tests.yml/badge.svg)](https://github.com/darthdemono/MediaLedger/actions/workflows/app-tests.yml)
[![Lint](https://github.com/darthdemono/MediaLedger/actions/workflows/lint.yml/badge.svg)](https://github.com/darthdemono/MediaLedger/actions/workflows/lint.yml)
[![CodeQL](https://github.com/darthdemono/MediaLedger/actions/workflows/codeql.yml/badge.svg)](https://github.com/darthdemono/MediaLedger/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/darthdemono/MediaLedger/badge)](https://scorecard.dev/viewer/?uri=github.com/darthdemono/MediaLedger)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

MediaLedger is a self-hosted journal for everything you watch, play, read and listen to. It is an early-stage fork of [Yamtrack](https://github.com/FuzzyGrim/Yamtrack) that aims to record not only what you finished, but also what you own, where it is available, what you thought of it and how it connects to other things.

**Status: early development.** Today MediaLedger behaves like Yamtrack with a few performance fixes. The features below under "Direction" are planned, not built. Expect breaking changes and do not rely on it for data you cannot recover.

## What works today (inherited from Yamtrack)

- Track movies, TV shows, anime, manga, games, books, comics and board games, with score, status, progress, repeats, dates and notes.
- Per-season and per-episode tracking for TV, a tracking history, custom entries and personal lists.
- A release calendar with an iCalendar feed, and release notifications through Apprise.
- Multiple users, OIDC and social sign-in, SQLite or PostgreSQL.
- Jellyfin, Plex and Emby integration, imports from Trakt, Simkl, MyAnimeList, AniList and Kitsu, and CSV export and import.

## Changes so far

- The home page now orders and slices in the database, so it stays fast with tens of thousands of entries (a 20,000-item library went from about 1.8 s to about 0.3 s to render).

## Direction

- Ownership kept separate from availability: owning something on a store or disc is different from it being on your server or a subscription.
- A native listening history, with ListenBrainz-compatible submission, to replace a separate scrobble server.
- Relations between works (franchises, adaptations, soundtracks) with the source of each link kept.
- Per-viewing reviews, Markdown export and import, and an exact round-trip back-up.
- Low memory use in a single container.

## Run it

There is no published image yet. Build and start it locally:

```bash
git clone https://github.com/darthdemono/MediaLedger.git
cd MediaLedger
docker build -t medialedger .
```

Then adapt `docker-compose.yml` to use `image: medialedger` and set `SECRET` to a long random value. Settings and environment variables are described in [docs/setup.md](docs/setup.md) and [docs/env-variables.md](docs/env-variables.md) (inherited from Yamtrack and still accurate for this fork).

## Develop

```bash
uv sync --locked
uv run ruff check src && uv run ruff format --check src
uv run src/manage.py test app users integrations lists events api --parallel
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Project quality and security practices, and where each one is met, are listed in [docs/project/best-practices.md](docs/project/best-practices.md).

## Security

Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md). Please do not open a public issue for a security problem.

## Licence and credit

AGPL-3.0, the same as Yamtrack. Copyright for the original code belongs to FuzzyGrim and contributors; modifications are copyright Jubair Hasan. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Metadata comes from third-party providers (TMDB, IGDB, MyAnimeList and others) under their own terms; you supply your own API keys.
