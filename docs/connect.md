# Connect Jellyfin, Navidrome and your phone

## Jellyfin, Plex, Emby and Kodi

**Settings, Integrations** shows one webhook address for each server. It contains a token that opens only the webhooks.

- Jellyfin: add the Webhook plugin, add a Generic destination with that address, and tick Play, Stop and user data events.
- Plex and Emby: paste the address into their webhook settings.
- Kodi: use a webhook add-on that sends the same JSON as Jellyfin.

**Settings, Integrations, Sync** can also push watched state back to Jellyfin and turn a franchise into a Jellyfin collection. Everything there is off until you choose it.

## Navidrome

1. Create an API key in **Settings, API keys** with the `listens:submit` scope (on by default).
2. Give Navidrome `ND_LISTENBRAINZ_BASEURL=http://medialedger:8000/1/`.
3. Paste the key in Navidrome's ListenBrainz settings.

Set `NAVIDROME_URL`, `NAVIDROME_USER` and `NAVIDROME_PASSWORD` to mirror your albums, loved songs and playlists.

## Phone scrobbling

Any app that can send to ListenBrainz with a custom server works: set the server to `https://your-address/1/` and the token to your API key. Apps that only speak Last.fm with a custom endpoint can use `https://your-address/2.0/`; **Music, Connections** shows what to enter.

## Sonarr, Radarr and Seerr

See [Environment variables](env-variables.md#sonarr-radarr-and-seerr-optional).
