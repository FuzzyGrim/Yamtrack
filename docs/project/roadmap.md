# Roadmap

What the project intends to do over the next year, in order, and what it will not do. Dates are not promised; the order is.

## Done

- 0.1 to 0.3: movies, shows, anime and games with ownership kept apart from availability, ratings and reviews, Backlog and Wishlist statuses, store library import, physical copies, duplicate merging, relations, export and backup, and a listening history with a ListenBrainz-compatible endpoint (see the [changelog](https://github.com/darthdemono/MediaLedger/blob/main/CHANGELOG.md)).

## Next, in order

1. **Music completion.** Cut Navidrome over to MediaLedger with a rollback path, a Koito import for old history, Jellyfin playback events as a listen source, and a Last.fm import that reads the export tool's file format.
2. **Relations and taxonomy.** A full franchise graph, comics facets, books and soundtrack links.
3. **Advanced games.** Rank snapshots, a save-file analyser adapter, achievements.
4. **Portability and automation.** A complete Markdown vault with version stamps, a command-line client that previews changes before applying them, and a secrets-manager connector.
5. **Reliability.** Configurable backups with restore tests, profiling against targets, upgrade tooling, health checks, multi-architecture images tested on real hardware.
6. **Project health.** A second maintainer and a second reviewer, per-file licence headers, a reproducible container build, and coverage above 90 percent for new apps.

## Will not do

- Cross-instance social networking.
- A public plugin marketplace.
- Running as a hosted multi-tenant service.
