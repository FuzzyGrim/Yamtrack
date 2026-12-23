# First run

1. Open the app and create your account. The first account is yours; turn registration off afterwards with `REGISTRATION=False`.
2. Pick a preset in **Settings, Navigation**: screen (films, shows, anime), play (games and board games) or everything. You can change single sections later.
3. Set your rating scale, theme and date format in **Settings, Preferences**. Light, dark and "follow the system" are there, as is a low data mode.
4. Add something: search from the top bar, or press `Ctrl+K`.
5. Bring your history: [Media imports](media-imports.md). Each import can be previewed first and undone from the report page.
6. Turn on backups before you have much to lose: [Backup and restore](backup.md).

To look around with made up entries first, run `python manage.py demo_data <username>` on a throwaway account.

## Import from each service

| Service | How |
| --- | --- |
| Trakt, Simkl, AniList, Steam | [Media imports](media-imports.md) |
| MyAnimeList, Kitsu, IMDb, Goodreads, StoryGraph, Letterboxd, HowLongToBeat | **Settings, Import**, pick the source and upload its export or give a username |
| Jellyfin | **Settings, Import** for history, [Connect](connect.md) for new plays |
| Plex, Emby | [Connect](connect.md) records new plays |
| Spotify, Last.fm, ListenBrainz, Koito, Navidrome | [Your ledger](ledger.md#importing-history) |
