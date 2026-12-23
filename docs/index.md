# MediaLedger

One self-hosted journal for everything you watch, play, read and listen to: what you finished, what you thought of it and how it connects to other things. What you own and where it is available are kept beside it.

[Set it up](setup.md){ .md-button .md-button--primary } [Recommended stack](stack.md){ .md-button } [Source](https://github.com/darthdemono/MediaLedger){ .md-button }

![Home with what is playing now and recent activity](assets/screenshots/home.webp)

The screenshots use a demo account. Covers come from the public sources, and the comments are real public reviews from Steam, TMDB and AniList, quoted with their handles.

## A tour

### Title pages

Art, the public score beside yours, your comment and every time you watched it.

![A film page](assets/screenshots/title.webp)

Games add the systems they run on, the store you hold them on and the time played.

![A game page](assets/screenshots/game.webp)

### Your lists

![The game library as a grid](assets/screenshots/library-games.webp)

![The anime list as rows](assets/screenshots/library-anime.webp)

### Music

Every play from your own server, with top artists, tracks and albums, and your own ratings on top.

![Music statistics](assets/screenshots/music.webp)

![Albums with ratings](assets/screenshots/albums.webp)

### Journal

![The journal overview](assets/screenshots/journal.webp)

### Public profile

Private until you open it, and you choose which sections and fields show.

![A public profile](assets/screenshots/public.webp)

### Imports and connections

![Import sources](assets/screenshots/import.webp)

![Connections and what each source has sent](assets/screenshots/connections.webp)

### On a phone

<p>
  <img src="assets/screenshots/mobile-home.webp" width="260" alt="Home on a phone">
  <img src="assets/screenshots/mobile-title.webp" width="260" alt="A film page on a phone">
</p>

## What you can do

- Track movies, TV shows, anime, manga, games, books, comics and board games with status, score, progress, repeats, dates and notes.
- Keep entries: every viewing, play or read is its own entry, with a half-star rating and a Markdown review that can hide spoilers.
- Keep **ownership** apart from **availability**: owning a game on a store is not the same as a film being on your Jellyfin server or a subscription.
- Import a Steam library as ownership without filling your Planning list with games you never started.
- Mirror a Jellyfin server so each title shows where it can be watched.
- Link works to each other: prequels and sequels, TMDB collections and Wikidata franchises.
- Track seasons and episodes, build custom lists, follow a release calendar and get release notifications.
- Sign in with a password, OIDC or social login, and use API tokens.
- Import from Trakt, Simkl, MyAnimeList, AniList, Kitsu, IMDb, Goodreads and Jellyfin, and record new plays from Jellyfin, Plex, Emby and Kodi.
- Export everything as JSONL (exact, re-importable) or Markdown (readable), and keep automatic backups.

## Start here

- [Setup](setup.md): run it with Docker.
- [Recommended stack](stack.md): Docker, Navidrome, Jellyfin, Lumae and Heroic.
- [Connections](connections.md): what each service can do.
- [First run](first-run.md): accounts, presets and imports.
- [Connect](connect.md): Jellyfin, Navidrome and phone scrobbling.
- [Sharing](sharing.md) and [backup and restore](backup.md).
- [Your ledger](ledger.md): entries, game statuses, ownership, music, relations, export and backup.
- [Environment variables](env-variables.md)
- [Media imports](media-imports.md)
- [API](api/api.md)
- [Fuzzing and testing](project/fuzzing.md): every kind of fuzzing used, and where.
- [Code reference (Doxygen)](https://medialedger.darthdemono.com/reference/)
