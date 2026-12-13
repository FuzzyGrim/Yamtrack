"""Pure parsing entry points for fuzzing, no database needed."""

import contextlib
import json

from ledger import markdown, services
from ledger.jsonl_import import convert
from ledger.spec import DATES, DATETIMES, DECIMALS


def run(data: bytes) -> None:
    """Feed arbitrary bytes to the untrusted-input parsers; nothing may escape."""
    text = data.decode("utf-8", errors="replace")
    services.parse_rating(text)
    match = markdown.FRONT.match(text)
    if match:
        with contextlib.suppress(ValueError):
            json.loads(match.group(1).splitlines()[0].split(": ", 1)[-1] or "0")
    try:
        value = json.loads(text)
    except ValueError:
        return
    for field in (*DATES, *DATETIMES, *DECIMALS, "title"):
        try:
            convert(field, value)
        # import_jsonl turns these into ValueError at its boundary
        except (ValueError, TypeError, KeyError, ArithmeticError, AttributeError):
            continue
