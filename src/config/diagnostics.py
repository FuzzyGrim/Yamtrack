"""Problem reports people can share: what broke and where, never whose data.

Built from an allow list, so a value cannot slip past a missed pattern: the
message template as written in the source, file, line, function, error type and
the URL pattern. Everything filled in at run time is dropped before it reaches
disk.
"""

import ast
import json
import logging
import platform
import re
import time
import traceback
from functools import lru_cache
from pathlib import Path

import django
from django.conf import settings

# errors whose message names code or database columns rather than what was in them
TELLING = {
    "AttributeError",
    "FieldError",
    "ImportError",
    "IntegrityError",
    "ModuleNotFoundError",
    "NameError",
    "OperationalError",
    "TypeError",
}
ADDRESSES = re.compile(r"\S*[/@\\]\S*|\b\d[\d.:]{6,}\b")
MAX_BYTES = 512 * 1024
CONNECTIONS = ("JELLYFIN_URL", "ML_NAVIDROME_DB", "PLEX_URL", "LASTFM_API_KEY")


@lru_cache(maxsize=256)
def _literals(path):
    """Every string written out in one source file."""
    try:
        tree = ast.parse(Path(path).read_bytes())
    except (OSError, SyntaxError, ValueError):
        return frozenset()
    return frozenset(
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    )


def _where(path):
    """Shorten a source path so it says nothing about the machine."""
    path = str(path)
    root = f"{settings.BASE_DIR}/"
    if path.startswith(root):
        return path.removeprefix(root)
    if "site-packages/" in path:
        return path.split("site-packages/")[-1]
    return Path(path).name


def _errors(error):
    """Describe an exception and what caused it."""
    chain = []
    while error is not None and len(chain) < 4:  # noqa: PLR2004
        name = type(error).__name__
        item = {
            "type": name,
            "frames": [
                f"{_where(frame.f_code.co_filename)}:{line} {frame.f_code.co_name}"
                for frame, line in traceback.walk_tb(error.__traceback__)
            ][-12:],
        }
        if name in TELLING:
            first = str(error).split("\n")[0]
            item["message"] = ADDRESSES.sub("...", first)[:200]
        chain.append(item)
        error = error.__cause__ or error.__context__
    return chain


def entry(record):
    """Turn a log record into the parts that are safe to share."""
    request = getattr(record, "request", None)
    match = getattr(request, "resolver_match", None)
    status = getattr(record, "status_code", None)
    if status == 404 and match is None:  # noqa: PLR2004  (scanners, not bugs)
        return None
    what = record.msg
    if not (isinstance(what, str) and what in _literals(record.pathname)):
        # a failed request already says what happened in its own line
        what = "" if match else "(message built while running, left out)"
    found = {
        "at": time.strftime("%Y-%m-%d %H:%M", time.gmtime(record.created)),
        "level": record.levelname,
        "where": f"{_where(record.pathname)}:{record.lineno} {record.funcName}",
        "what": getattr(record, "report", None) or what,
    }
    if match is not None:
        found["request"] = f"{request.method} /{match.route} -> {status or '?'}"
    error = record.exc_info[1] if record.exc_info else None
    if error is None and isinstance(record.args, tuple):
        # logger.warning("...: %s", error) carries no traceback, only the object
        error = next((a for a in record.args if isinstance(a, BaseException)), None)
    if error is not None:
        found["errors"] = _errors(error)
    return found


class DiagnosticsHandler(logging.Handler):
    """Keep warnings and errors, already stripped, next to the database."""

    def emit(self, record):
        """Append one line; keep one older file."""
        try:
            found = entry(record)
            if found is None:
                return
            path = Path(settings.DIAGNOSTICS_FILE)
            # ponytail: processes may race on the swap and lose a few lines
            if path.exists() and path.stat().st_size > MAX_BYTES:
                path.replace(path.with_suffix(".old"))
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(found) + "\n")
        except Exception:  # noqa: BLE001  (logging must never break the caller)
            self.handleError(record)


def _entries():
    """Read what was kept, oldest first."""
    path = Path(settings.DIAGNOSTICS_FILE)
    for file in (path.with_suffix(".old"), path):
        if not file.exists():
            continue
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                yield json.loads(line)
            except ValueError:
                continue


def report(limit=60):
    """Build the text to paste into a bug report, repeats counted once."""
    groups = {}
    for found in _entries():
        at = found.pop("at", "")
        key = json.dumps(found, sort_keys=True)
        count = groups.pop(key, (0, "", found))[0]
        groups[key] = (count + 1, at, found)  # re-inserting keeps newest last

    database = settings.DATABASES["default"]["ENGINE"].rsplit(".", 1)[-1]
    connected = [name for name in CONNECTIONS if getattr(settings, name, None)]
    lines = [
        "MediaLedger problem report",
        (
            f"version {settings.VERSION}, python {platform.python_version()}, "
            f"django {django.get_version()}, {database}, {platform.system()}"
        ),
        f"connected: {', '.join(connected) or 'nothing'}",
        (
            "Holds code locations and error types only: no titles, names, "
            "addresses or keys."
        ),
        "",
        f"{len(groups)} different problems, newest first.",
    ]
    for count, at, found in list(groups.values())[::-1][:limit]:
        lines += ["", f"## {count}x, last {at} UTC, {found['level']}"]
        if "request" in found:
            lines.append(f"request: {found['request']}")
        if found["what"]:
            lines.append(f"what: {found['what']}")
        lines.append(f"logged at: {found['where']}")
        for error in found.get("errors", []):
            lines.append(f"{error['type']}: {error.get('message', '')}".rstrip(": "))
            lines += [f"    {frame}" for frame in error["frames"]]
    return "\n".join(lines) + "\n"
