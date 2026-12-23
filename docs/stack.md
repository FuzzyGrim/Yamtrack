# Recommended stack

This is the set MediaLedger is developed against. Nothing on this page is required: every part can be left out, and the rest keeps working.

## Docker

The published image plus Redis, with SQLite in a folder beside the Compose file. Follow [Setup](setup.md), then turn on [backups](backup.md).

```sh
curl -O https://raw.githubusercontent.com/darthdemono/MediaLedger/main/docker-compose.yml
# set SECRET to a long random value, and TZ to your time zone
docker compose up -d
```

Put the other servers on the same Docker network, so they can reach each other by container name. The examples below assume `medialedger`, `navidrome` and `jellyfin`.

## Navidrome

Navidrome sends each play to MediaLedger as if it were ListenBrainz.

1. In **Settings, API keys**, create a key with the `listens:submit` scope.
2. Give Navidrome `ND_LISTENBRAINZ_BASEURL=http://medialedger:8000/1/`.
3. Paste the key as the ListenBrainz token in Navidrome's own settings.

Then give MediaLedger a read-only Navidrome account for cover art, playing now and the album mirror:

```yaml
- NAVIDROME_URL=http://navidrome:4533
- NAVIDROME_USER=medialedger
- NAVIDROME_PASSWORD_FILE=navidrome_password
```

Plays made while the link was down can be filled in from Navidrome's database: mount `navidrome.db` read-only and set `ML_NAVIDROME_DB` to its path. It is read every ten minutes, and a play seen both ways is stored once. Loved songs can be synced in either direction under **Settings, Integrations, Sync**.

## Jellyfin

| What you want | Set |
| --- | --- |
| Titles on the server marked as available | `JELLYFIN_URL`, `JELLYFIN_API_KEY` |
| What is playing now | `JELLYFIN_URL`, `JELLYFIN_NOW_KEY` |
| Plays recorded as they happen | The webhook below |

For the webhook, open **Settings, Integrations**, copy the Jellyfin address, and add it as a Generic destination in Jellyfin's Webhook plugin with Play, Stop and user data events ticked. Marking a title as played back in Jellyfin, and turning a franchise into a Jellyfin collection, are both off until you choose them under **Settings, Integrations, Sync**.

With more than one account, say who is who with `ML_JELLYFIN_USERS=jellyfin_name:medialedger_name` and `ML_NAVIDROME_USERS` in the same shape.

## Lumae

[Lumae](https://lumaemusic.app/) is a music player for Android and iPhone. It plays from Navidrome or Jellyfin and needs AudioMuse-AI with its own plugin, which its guide covers.

- Plays go through your music server, so the Navidrome setup above is what records them.
- Lumae can import listening history from Koito. MediaLedger answers the [Koito compatible API](api/koito-compat.md), so the address to give it is your MediaLedger one, with an API key.

The second point has not been tried with the Lumae app itself. The routes are built from Koito's, so if an import fails, please open an issue with what the app said.

## Heroic Games Launcher

Two separate things: what you own, and what you are playing.

**What you own.** Open **Settings, Game library, Import a store library**, choose the Heroic format and upload Heroic's library cache. `legendary_library.json` (Epic) and `nile_library.json` (Amazon) are in `store_cache`:

- Flatpak: `~/.var/app/com.heroicgameslauncher.hgl/config/heroic/store_cache/`
- Native: `~/.config/heroic/store_cache/`

The GOG cache file (`gog_library.json`) lists its games under a different key, and the import does not read it yet.

**What you are playing.** `tools/ml-game-watcher.py --auto` runs on the gaming PC. It reads Heroic's log, so a game started from Heroic shows under Playing now, and the minutes are added to the game of the same name when it closes. Run it as a user service:

```sh
mkdir -p ~/.local/share/medialedger ~/.config/medialedger ~/.config/systemd/user
cp tools/ml-game-watcher.py ~/.local/share/medialedger/
cp tools/ml-game-watcher.service ~/.config/systemd/user/
(umask 077; printf 'ML_URL=%s\nML_TOKEN=%s\n' http://localhost:8000 YOUR_API_KEY > ~/.config/medialedger/watcher.env)
systemctl --user daemon-reload
systemctl --user enable --now ml-game-watcher.service
```

Details and the endpoint for your own tools are in [Games playing now](api/playing-now.md).
