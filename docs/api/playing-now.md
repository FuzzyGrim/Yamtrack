# Games playing now

MediaLedger shows the game you are playing on the Now playing page. It has an open endpoint, so any tool can report a game: a launcher plugin, a script, a Discord presence bridge, a process watcher. Nothing here is tied to one source.

## Endpoint

`POST /ml/games/playing`

Send the same token header the ListenBrainz endpoint uses (create an API key under **Settings, API keys**):

```
Authorization: Token <your token>
Content-Type: application/json
```

| Field | Meaning |
| --- | --- |
| `title` | Game name. Required unless `stopped` is true. |
| `source` | Your tool's name. Each source has its own entry, so two tools do not overwrite each other. |
| `details`, `state` | Optional text shown under the title. |
| `image` | Optional cover URL. |
| `started_at` | Optional start time, epoch seconds. |
| `stopped` | `true` clears the game for that `source`. |

Send the request again every 30 seconds while the game runs. A game that stops reporting disappears after 90 seconds.

```
curl -X POST http://localhost:8000/ml/games/playing \
  -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" \
  -d '{"title": "Tetris", "source": "my script"}'
```

## Included helper

`tools/ml-game-watcher.py` uses only the Python standard library and has two modes:

- Discord Rich Presence: it listens on a `discord-ipc-N` socket and forwards what games announce.
- Process watching: `--proc 'regex=Game name'` reports a game while a process whose command line matches the regex is running. Add `--no-ipc` to skip the Discord socket. `--detail 'regex=Text'` shows Text under the game while a process matching the regex runs.

```
ML_URL=http://localhost:8000 ML_TOKEN=... python3 tools/ml-game-watcher.py --no-ipc --proc 'eldenring=Elden Ring'
```

## Recognising games automatically

`GET /ml/games/titles` (same token) returns `{"titles": [...]}`, the games you track. `tools/ml-game-watcher.py --auto` fetches that list every five minutes and reports any tracked game whose program is running, using the real process start time, and clears it when the program ends. No per-game rule is needed: add a game to your library and it is recognised. `--detail 'regex=Text'` still adds a detail line while a matching process runs.

With Heroic Games Launcher (Flatpak or native), `--auto` also reads the launcher's log, so any game started from Heroic shows while it runs, whatever its program is called. One game is reported at a time, the one started last.

## Playtime

When a session ends, its minutes are added to the game of the same name that you track, and Home lists it under Recent activity. Sessions under a minute and games you do not track are not counted. If the watcher stops without saying so, the session counts up to its last report.

## Keep it running (Linux, systemd)

`tools/ml-game-watcher.service` is a user unit that runs the watcher with `--auto --no-ipc`, starts it at login and restarts it if it stops. From the repository folder:

```
mkdir -p ~/.local/share/medialedger ~/.config/medialedger ~/.config/systemd/user
cp tools/ml-game-watcher.py ~/.local/share/medialedger/
cp tools/ml-game-watcher.service ~/.config/systemd/user/
(umask 077; printf 'ML_URL=%s\nML_TOKEN=%s\n' http://localhost:8000 YOUR_TOKEN > ~/.config/medialedger/watcher.env)
systemctl --user daemon-reload
systemctl --user enable --now ml-game-watcher.service
journalctl --user -u ml-game-watcher.service -f
```

Replace the address and `YOUR_TOKEN` with your own. To stop and remove it: `systemctl --user disable --now ml-game-watcher.service`.
