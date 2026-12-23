#!/usr/bin/env python3
# ruff: noqa
"""Forward Discord Rich Presence from your games to MediaLedger "Playing now".

Games talk to Discord over a local socket (discord-ipc-N). This script listens on
one of those sockets, answers the handshake, and forwards each SET_ACTIVITY it
receives to MediaLedger's open endpoint. Start it before Discord, or use a free
slot with --ipc 1 when Discord already holds slot 0 (most games try 0 to 9).

    ML_URL=http://127.0.0.1:8100 ML_TOKEN=... ./ml-game-watcher.py --names 123456=Warframe

Only the Python standard library is used. Linux and macOS (unix sockets).
"""

import argparse
import json
import os
import re
import socket
import struct
import threading
import time
import urllib.request
from datetime import datetime

HEARTBEAT = 30


def post(url, token, body):
    req = urllib.request.Request(  # noqa: S310
        url.rstrip("/") + "/ml/games/playing",
        json.dumps(body).encode(),
        {"Authorization": f"Token {token}", "Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=10).read()  # noqa: S310
    except OSError as err:
        print("send failed:", err)


def read_frame(conn):
    head = conn.recv(8)
    if len(head) < 8:  # noqa: PLR2004
        return None, None
    op, size = struct.unpack("<II", head)
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            return None, None
        data += chunk
    return op, json.loads(data or b"{}")


def send_frame(conn, op, payload):
    raw = json.dumps(payload).encode()
    conn.sendall(struct.pack("<II", op, len(raw)) + raw)


def serve(conn, args):
    client_id, current = "", None
    stop = threading.Event()

    def beat():
        while not stop.wait(HEARTBEAT):
            if current:
                post(args.url, args.token, current)

    threading.Thread(target=beat, daemon=True).start()
    try:
        while True:
            op, msg = read_frame(conn)
            if op is None or op == 2:  # noqa: PLR2004
                break
            if op == 0:  # handshake
                client_id = str(msg.get("client_id", ""))
                send_frame(
                    conn,
                    1,
                    {
                        "cmd": "DISPATCH",
                        "evt": "READY",
                        "data": {"v": 1, "user": {"id": "0", "username": "ml"}},
                        "nonce": None,
                    },
                )
            elif op == 1 and msg.get("cmd") == "SET_ACTIVITY":
                act = (msg.get("args") or {}).get("activity")
                if act:
                    start = (act.get("timestamps") or {}).get("start")
                    current = {
                        "title": act.get("name")
                        or args.names.get(client_id)
                        or act.get("details")
                        or client_id,
                        "source": "Discord RPC",
                        "details": act.get("details", ""),
                        "state": act.get("state", ""),
                        "started_at": (
                            start / 1000 if start and start > 1e11 else start
                        ),
                    }
                    current = {k: v for k, v in current.items() if v}
                    post(args.url, args.token, current)
                else:
                    if current:
                        post(
                            args.url,
                            args.token,
                            {"stopped": True, "source": "Discord RPC"},
                        )
                    current = None
                send_frame(
                    conn,
                    1,
                    {
                        "cmd": "SET_ACTIVITY",
                        "data": act,
                        "evt": None,
                        "nonce": msg.get("nonce"),
                    },
                )
    finally:
        stop.set()
        if current:
            post(args.url, args.token, {"stopped": True, "source": "Discord RPC"})
        conn.close()


def started_at(pid):
    """Epoch start time of a process, from /proc."""
    with open(f"/proc/{pid}/stat") as f:
        ticks = int(f.read().rsplit(")", 1)[1].split()[19])
    with open("/proc/uptime") as f:
        up = float(f.read().split()[0])
    return time.time() - up + ticks / os.sysconf("SC_CLK_TCK")


def running(pattern):
    """Start time of the oldest process whose command line matches, or None."""
    skip = own_family()  # the service wrapper repeats the pattern in its own arguments
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) in skip:
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                line = f.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if re.search(pattern, line):
            try:
                found.append(started_at(pid))
            except (OSError, ValueError, IndexError):
                found.append(time.time())
    return min(found) if found else None


def short_title(title):
    """Drop the edition: 'Bloodborne: Complete Edition' -> 'Bloodborne'."""
    return re.split(r":| - ", title)[0].strip()


def squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def fetch_titles(args):
    """Ask the server which games you track: {squashed short title: display name}."""
    req = urllib.request.Request(  # noqa: S310
        args.url.rstrip("/") + "/ml/games/titles",
        headers={"Authorization": f"Token {args.token}"},
    )
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=10).read())  # noqa: S310
    except (OSError, ValueError):
        return None
    found = {}
    for title in data.get("titles", []):
        name = short_title(title)
        key = squash(name)
        if len(key) >= 5 and not key.isdigit():  # noqa: PLR2004
            found[key] = name
    return found


HEROIC_LIBRARIES = (
    "~/.var/app/com.heroicgameslauncher.hgl/config/heroic/sideload_apps/library.json",
    "~/.config/heroic/sideload_apps/library.json",
)
GENERIC = {"start", "launcher", "game", "run", "play", "main"}


def heroic_titles():
    """Map program names of Heroic sideloaded games to their titles, e.g. masseffect1."""
    found = {}
    for path in HEROIC_LIBRARIES:
        try:
            with open(os.path.expanduser(path)) as f:
                games = json.load(f).get("games", [])
        except (OSError, ValueError, AttributeError):
            continue
        for game in games:
            exe = (game.get("install") or {}).get("executable") or ""
            stem = os.path.splitext(os.path.basename(exe))[0]
            key = squash(re.sub(r"^start[-_.]?", "", stem, flags=re.I) or stem)
            if len(key) >= 6 and key not in GENERIC:  # noqa: PLR2004
                name = re.sub(r"\s*\([^)]*\)\s*$", "", game.get("title") or stem)
                found.setdefault(key, name.strip())
    return found


HEROIC_SESSIONS = (  # (launcher log, playtime store) for the Flatpak and native Heroic
    (
        "~/.var/app/com.heroicgameslauncher.hgl/.local/state/Heroic/logs/heroic.log",
        "~/.var/app/com.heroicgameslauncher.hgl/config/heroic/store/timestamp.json",
    ),
    (
        "~/.local/state/Heroic/logs/heroic.log",
        "~/.config/heroic/store/timestamp.json",
    ),
)
HEROIC_PROCESS = r"heroicgameslauncher|/heroic( |$)|Heroic/heroic"
LINE = re.compile(r"^\((\d\d):(\d\d):(\d\d)\)(.*)$", re.M)
LAUNCH = re.compile(r"\bLaunching (.+) \(([^()\s]+)\)\s*$")
CLOSED = re.compile(r"Stopping (Power Saver|Display Sleep) Blocker")


def dated(log, written):
    """Give each log line a full time.

    Heroic logs the clock only, so count back from when the file was last written:
    a later clock than the line below it means the day before.
    """
    day = list(time.localtime(written)[:3])
    later, out = written, []
    for hour, minute, second, text in reversed(LINE.findall(log)):
        clock = (int(hour), int(minute), int(second))
        stamp = time.mktime((*day, *clock, 0, 0, -1))
        while stamp > later + 60:
            day[2] -= 1  # mktime normalises day 0 to the month before
            stamp = time.mktime((*day, *clock, 0, 0, -1))
        later = stamp
        out.append((stamp, text))
    return out[::-1]


def heroic_sessions(sessions=HEROIC_SESSIONS):
    """Return {title: start time} for games Heroic launched and has not seen exit.

    Heroic logs "Launching Title (app)", lifts its sleep blockers when the game
    closes and writes lastPlayed to its store then. Either one ends a session.
    """
    found = {}
    for log_path, store_path in sessions:
        try:
            path = os.path.expanduser(log_path)
            with open(path, errors="replace") as f:
                log = f.read()
            written = os.path.getmtime(path)
            with open(os.path.expanduser(store_path)) as f:
                store = json.load(f)
        except (OSError, ValueError):
            continue
        running = []  # (title, app, start), newest last
        for stamp, text in dated(log, written):
            if hit := LAUNCH.search(text):
                running.append((hit[1], hit[2], stamp))
            elif CLOSED.search(text) and running and stamp > running[-1][2]:
                running.pop()
        for title, app, start in running:
            last = (store.get(app) or {}).get("lastPlayed", "")
            try:
                ended = datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp()
            except ValueError:
                ended = 0
            if ended < start - 5:
                found[title] = start
    return found


def heroic_art(sessions=HEROIC_SESSIONS):
    """Return {title: cover address} for the games you added to Heroic yourself."""
    art = {}
    for _log, store_path in sessions:
        config = os.path.dirname(os.path.dirname(os.path.expanduser(store_path)))
        try:
            with open(os.path.join(config, "sideload_apps", "library.json")) as f:
                games = json.load(f).get("games", [])
        except (OSError, ValueError):
            continue
        for game in games:
            url = game.get("art_square") or game.get("art_cover") or ""
            if url.startswith("https://"):
                art[game.get("title", "")] = url
    return art


def merge_heroic(found, launched, titles):
    """Add Heroic's running games to the process hits without listing one twice."""
    for title, start in launched.items():
        key = squash(short_title(title))
        name = next((n for k, n in titles.items() if k in key), title)
        if not any(squash(short_title(n)) == squash(short_title(name)) for n in found):
            found[name] = start
    return found


def newest(found):
    """The game started last: one source reports one game at a time."""
    return dict([max(found.items(), key=lambda hit: hit[1])]) if found else {}


def own_family():
    """This script's pid plus its parents, so the service that runs it is never a game."""
    pids, pid = set(), os.getpid()
    while pid > 1 and pid not in pids:
        pids.add(pid)
        try:
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return pids


def candidates(pid):
    """What a process calls itself: its program, not every word of its arguments."""
    out = []
    try:
        out.append(os.readlink(f"/proc/{pid}/exe"))
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            parts = f.read().decode(errors="replace").split("\0")
    except OSError:
        return out
    out.append(parts[0])
    out += [p for p in parts[1:] if re.search(r"\.(exe|appimage|x86_64|bin)$", p, re.I)]
    return out


def detect(titles):
    """Return {display name: start time} for tracked games running right now."""
    skip, hits = own_family(), {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) in skip:
            continue
        text = squash(" ".join(candidates(pid)))
        for key, name in titles.items():
            if key in text:
                try:
                    start = started_at(pid)
                except (OSError, ValueError, IndexError):
                    start = time.time()
                hits[name] = min(start, hits.get(name, start))
    return hits


def watch_auto(args):
    """Report whichever tracked game is running, with nothing set up per game."""
    titles, fetched, live, art = {}, 0, {}, {}
    details = [p.split("=", 1) for p in args.detail if "=" in p]
    while True:
        if time.time() - fetched > 300:  # noqa: PLR2004
            titles = fetch_titles(args) or titles
            for key, name in heroic_titles().items():
                titles.setdefault(key, name)  # tracked titles win over library names
            art = {squash(short_title(t)): u for t, u in heroic_art().items()}
            fetched = time.time()
        found = detect(titles)
        if running(HEROIC_PROCESS):
            merge_heroic(found, heroic_sessions(), titles)
        now = newest(found)
        for name, start in now.items():
            live[name] = start
            body = {"title": name, "source": "This PC", "started_at": start}
            if cover := art.get(squash(short_title(name))):
                body["image"] = cover
            text = next((t for pat, t in details if running(pat)), "")
            if text:
                body["details"] = text
            post(args.url, args.token, body)
        gone = set(live) - set(now)
        for name in gone:
            del live[name]
        if gone and not now:  # a newer game replaces the old one on the server
            post(args.url, args.token, {"stopped": True, "source": "This PC"})
        time.sleep(HEARTBEAT / 2)


def watch_processes(args):
    """Report a game while its process runs: --proc 'regex=Game name'."""
    rules = [p.split("=", 1) for p in args.proc if "=" in p]
    details = [p.split("=", 1) for p in args.detail if "=" in p]
    live = {}
    while True:
        for pattern, title in rules:
            started = running(pattern)
            if started:
                live[title] = started
                body = {"title": title, "source": "This PC", "started_at": started}
                text = next((t for pat, t in details if running(pat)), "")
                if text:
                    body["details"] = text
                post(args.url, args.token, body)
            elif title in live:
                del live[title]
                post(args.url, args.token, {"stopped": True, "source": "This PC"})
        time.sleep(HEARTBEAT / 2)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=os.environ.get("ML_URL", "http://127.0.0.1:8100"))
    ap.add_argument("--token", default=os.environ.get("ML_TOKEN", ""))
    ap.add_argument("--ipc", type=int, default=0, help="socket slot, discord-ipc-N")
    ap.add_argument(
        "--names",
        nargs="*",
        default=[],
        help="client_id=Game name, for games that send no name",
    )
    ap.add_argument(
        "--proc",
        nargs="*",
        default=[],
        help="regex=Game name: report that game while a matching process runs",
    )
    ap.add_argument(
        "--detail",
        nargs="*",
        default=[],
        help="regex=Text: show Text under the game while a matching process runs",
    )
    ap.add_argument(
        "--auto",
        action="store_true",
        help="recognise the games you track by their program name, no rules needed",
    )
    ap.add_argument("--no-ipc", action="store_true", help="skip the Discord socket")
    args = ap.parse_args()
    args.names = dict(n.split("=", 1) for n in args.names if "=" in n)
    if not args.token:
        raise SystemExit("set ML_TOKEN (your MediaLedger token) or pass --token")
    if args.proc:
        threading.Thread(target=watch_processes, args=(args,), daemon=True).start()
    if args.auto:
        threading.Thread(target=watch_auto, args=(args,), daemon=True).start()
    if args.no_ipc:
        threading.Event().wait()
    base = os.environ.get("XDG_RUNTIME_DIR") or os.environ.get("TMPDIR") or "/tmp"  # noqa: S108
    path = os.path.join(base, f"discord-ipc-{args.ipc}")
    if os.path.exists(path):
        try:
            os.unlink(path)
        except OSError:
            raise SystemExit(
                f"{path} is in use (is Discord running? try --ipc 1)"
            ) from None
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    srv.listen(5)
    print("listening on", path)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=serve, args=(conn, args), daemon=True).start()


if __name__ == "__main__":
    main()
