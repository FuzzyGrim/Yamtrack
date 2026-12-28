# Media Imports

Most media import sources can be used directly by entering your username or importing via CSV without any additional configuration. This guide covers only those services that may require special setup for certain scenarios.

!!! note
    The import process matches your data with the IDs from the sources that Yamtrack uses. Each media type uses different sources, so make sure to have them properly configured. See [Media Sources](env-variables.md#media-sources) for more information.

## Trakt

Importing by public username or with OAuth uses the Trakt API, which requires your own Trakt application. Yamtrack no longer includes a default Client ID, as Trakt rejects the one it used to share between all installations.

If you don't want to create an application, you can import the zip file exported from the Trakt website instead, which needs no configuration.

### Public Profile Import

If you have a public Trakt profile, you can import your media by entering your public username, after setting up a Client ID:

1. Create a Trakt application at [Trakt API Apps](https://app.trakt.tv/settings/apps) and copy its **Client ID**
2. Configure the following environment variable:

| Environment Variable | Description          |
| -------------------- | -------------------- |
| `TRAKT_API`          | Your Trakt Client ID |

If you use Docker, recreate the Yamtrack container to apply the change, then run the import.

Public profile imports do not require OAuth or a client secret.

### Private Profile Import (OAuth)

For private Trakt profiles, you'll need to set up OAuth authentication:

1. Create a Trakt application at [Trakt API Apps](https://app.trakt.tv/settings/apps)
2. Set the **Redirect URI** to: `https://your_domain.com/import/trakt/private`
3. Configure the following environment variables:

| Environment Variable | Description              |
| -------------------- | ------------------------ |
| `TRAKT_API`          | Your Trakt Client ID     |
| `TRAKT_API_SECRET`   | Your Trakt Client Secret |

---

## Simkl

Create a SIMKL application: <https://simkl.com/settings/developer/new/custom-search/>

### Configuration

| Environment Variable | Description                                                                                                                                                  |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `SIMKL_ID`           | Simkl API key for importing media. A default key is provided, but you can obtain your own at [Simkl Developer](https://simkl.com/settings/developer/).       |
| `SIMKL_SECRET`       | Simkl API secret for importing media. A default secret is provided, but you can obtain your own at [Simkl Developer](https://simkl.com/settings/developer/). |

---

## AniList

Entries are imported with their MyAnimeList ID when AniList links one, otherwise they are imported from AniList.

### Public Profile Import

If you have a public AniList profile, you can import your media by simply entering your username.

### Private Profile Import (OAuth)

For private AniList profiles, you'll need to set up OAuth authentication:

1. Go to <https://anilist.co/settings/developer> and create a new application
2. Set the **Redirect URI** to: `https://your_domain.com/import/anilist/private`
3. Configure the following environment variables:

| Environment Variable | Description                |
| -------------------- | -------------------------- |
| `ANILIST_ID`         | Your AniList Client ID     |
| `ANILIST_SECRET`     | Your AniList Client Secret |

## Steam

### Configuration

Steam import requires a Steam API key and your Steam ID 64.

1. Get your Steam API key at <https://steamcommunity.com/dev/apikey>
2. Configure the following environment variable:

| Environment Variable | Description        |
| -------------------- | ------------------ |
| `STEAM_API_KEY`      | Your Steam API key |

### Import Requirements

- **Steam ID 64**: Instead of your Steam username, you must provide your Steam ID 64. You can find it on your Steam account details page under your username.
- **Profile Visibility**: Your Steam profile must be public if the API key you are using is not linked to the Steam ID you are requesting.

## TV Time

TV Time is shutting down, but you can still import your TV data from the official
GDPR data export.

1. Request your data at <https://gdpr.tvtime.com/gdpr/self-service> and download
   the export.
2. On the import page, keep the frequency set to **One Time Import** and upload the
   whole `.zip` archive — you do not need to extract it. YamTrack automatically
   picks out the relevant files from the export.

Most exports are unencrypted. If yours is password-protected, extract it and upload
its files as a new zip without a password.

### What gets imported

- **Watched shows, seasons and episodes**, including progress and completion
  status. Series are matched to The Movie Database through their TheTVDB ids,
  falling back to a title search when TMDB has no TheTVDB link for the show
  (common for reboots and very new shows). Several TheTVDB entries that resolve
  to the same TMDB show are merged into one.
- **Followed shows** you have not started yet are added to your list with a
  `Planning` status.
- **Watched movies**, marked as `Completed`. Movies you added to your watchlist
  are imported with a `Planning` status.
- **Custom lists**, recreated as YamTrack custom lists with their series members.

### Limitations

- **Movies are matched by title**, because TV Time exports them without a
  TheTVDB, TMDB or IMDb id. Titles are kept in their original language; when an
  exact search finds nothing, the importer retries with decorative characters
  and spacing normalized (which helps stylized non-English titles). Any movie
  that still can't be matched is listed in the import summary so you can add it
  manually — it is worth reviewing imported movies afterwards.
- **Comments are not imported.** TV Time exports them without an identifier that
  can be matched to The Movie Database.
- **Movies inside custom lists** are added when the same movie also appears in
  your watch history (they are matched by TV Time's internal id to the movie that
  was already resolved to The Movie Database). A list movie that you never watched
  or added to your watchlist can't be matched and is reported.
- **Ratings** are exported as an undocumented "vote" value that cannot be reliably
  converted to a 0–10 score, so scores are skipped. Rated episodes are still
  imported as watched.
- Episodes are matched to The Movie Database using their TheTVDB episode id, so
  shows that TheTVDB and TMDB number differently (common for long-running anime)
  are imported correctly. This means an extra lookup per mismatched episode, so
  large anime libraries take longer to import. Any episode that still cannot be
  matched is listed in the import summary.

## Yamtrack CSV format

Use this format to bulk-import media into YamTrack. Every row represents a single media instance.

The order of rows matters for TV data: import `tv` rows first, then `season` rows, then `episode` rows. Episodes depend on their parent season, and seasons depend on their parent TV show.

| Column Title   | Required? | Example Value                                  | Notes                                                                                                                                                                           |
| -------------- | --------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| media_id       | No        | 12345                                          | ID of the item on the chosen provider. Must be unique per `(source, media_type)`. Leave blank to let YamTrack fetch the title from the provider automatically with the `title`. |
| source         | **Yes**   | tmdb                                           | One of: `tmdb`, `mal`, `anilist`, `mangaupdates`, `igdb`, `openlibrary`, `hardcover`, `comicvine`, `manual`.                                                                    |
| media_type     | **Yes**   | movie                                          | One of: `tv`, `season`, `episode`, `movie`, `anime`, `manga`, `game`, `book`, `comic`. For TV data, rows must be ordered as `tv`, then `season`, then `episode`.                |
| title          | No        | Inception                                      | Leave blank to let YamTrack fetch the title from the provider automatically with the `media_id`.                                                                                |
| image          | No        | <https://image.tmdb.org/t/p/w500/qmDpIH...jpg> | Public poster/cover URL. Leave blank to auto-fetch from the provider automatically with the `media_id` or `title`.                                                              |
| season_number  | Cond.     | 2                                              | Required when `media_type = season`; also required (together with `episode_number`) when `media_type = episode`.                                                                |
| episode_number | Cond.     | 5                                              | Required when `media_type = episode`; ignored otherwise.                                                                                                                        |
| score          | No        | 8.5                                            | Decimal 0–10 (stored as a 100-point integer internally).                                                                                                                        |
| status         | **Yes**   | Completed                                      | One of: `Completed`, `In progress`, `Planning`, `Paused`, `Dropped`. Capitalisation must match.                                                                                 |
| notes          | No        | Watched in cinema                              | Free-text.                                                                                                                                                                      |
| start_date     | No        | 2023-01-16 03:56:13+00:00                      | Full ISO-8601 **timestamp with timezone** `YYYY-MM-DD HH:MM:SS±HH:MM`.                                                                                                          |
| end_date       | No        | 2023-02-10 22:15:00+00:00                      | Same format as `start_date`.                                                                                                                                                    |
| progress       | No        | 10                                             | Numeric progress (e.g., chapters, pages, minutes). Ignored for tv and season because progress is tracked with episode rows.                                                     |
