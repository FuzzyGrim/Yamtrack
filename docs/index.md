# MediaLedger

MediaLedger is one self-hosted tracker for everything you watch, play, read and listen to: movies, shows, anime, games, books, comics, board games and music in a single journal, with ratings, reviews, progress, links between works and a listen history. It records what you finished, what you thought of it and how it connects to other things; what you own and where it is available are extras kept beside it.

## What you can do

- Track movies, TV shows, anime, manga, games, books, comics and board games with status, score, progress, repeats, dates and notes.
- Keep entries: every viewing, play or read is its own entry, with a half-star rating and a Markdown review that can hide spoilers.
- Keep **ownership** apart from **availability**: owning a game on a store is not the same as a film being on your Jellyfin server or a subscription.
- Import a Steam library as ownership without filling your Planning list with games you never started.
- Mirror a Jellyfin server so each title shows where it can be watched.
- Link works to each other: prequels and sequels, TMDB collections and Wikidata franchises.
- Track seasons and episodes, build custom lists, follow a release calendar and get release notifications.
- Sign in with a password, OIDC or social login, and use API tokens.
- Import from Trakt, Simkl, MyAnimeList, AniList, Kitsu, IMDb, Goodreads, Plex, Jellyfin and Emby.
- Export everything as JSONL (exact, re-importable) or Markdown (readable), and keep automatic backups.

## Start here

- [Setup](setup.md): run it with Docker.
- [Your ledger](ledger.md): entries, game statuses, ownership, music, relations, export and backup.
- [Environment variables](env-variables.md)
- [Media imports](media-imports.md)
- [API](api/api.md)
- [Fuzzing and testing](project/fuzzing.md): every kind of fuzzing used, and where.
- [Code reference (Doxygen)](https://medialedger.darthdemono.com/reference/)
