"""Fuzz entry points for the listen parsers and importers, no database needed.

Three styles share this module so each is labelled where it lives:
  run            mutation-based: raw mutated bytes (coverage-guided under Atheris)
  run_structured generation-based: a listen record built from the fuzzer's bytes
                 (coverage-guided under Atheris, so grammar-aware and gray-box)
"""
# ruff: noqa: PLR0911, PLR2004  (a random-value builder is a branch per type)

import json

from listens import importers, parsers


def run(data: bytes) -> None:
    """Feed arbitrary bytes to every parser; only ValueError may escape."""
    text = data.decode("utf-8", errors="replace")
    try:
        loaded = json.loads(text)
    except (ValueError, RecursionError):
        return
    for parse in (parsers.listenbrainz, parsers.spotify, parsers.lastfm):
        try:
            parse(loaded)
        except ValueError:
            continue
    try:
        list(importers._records(data))
    except ValueError:
        return


def _value(fdp, depth=0):
    """Build a random JSON value, usually of a plausible type."""
    kind = fdp.ConsumeIntInRange(0, 6 if depth < 3 else 4)
    if kind == 0:
        return fdp.ConsumeUnicodeNoSurrogates(20)
    if kind == 1:
        return fdp.ConsumeIntInRange(-(2**40), 2**40)
    if kind == 2:
        return fdp.ConsumeFloat()
    if kind == 3:
        return None
    if kind == 4:
        return fdp.ConsumeBool()
    if kind == 5:
        return [_value(fdp, depth + 1) for _ in range(fdp.ConsumeIntInRange(0, 3))]
    return {
        fdp.ConsumeUnicodeNoSurrogates(12): _value(fdp, depth + 1)
        for _ in range(fdp.ConsumeIntInRange(0, 4))
    }


KEYS = (
    "listened_at",
    "track_metadata",
    "artist_name",
    "track_name",
    "additional_info",
    "duration_ms",
    "ts",
    "ms_played",
    "date",
    "uts",
    "artist",
    "#text",
    "name",
)


def run_structured(data: bytes) -> None:
    """Build a record that uses the real field names with random values."""
    import atheris  # noqa: PLC0415 (only the fuzz harness has it)

    fdp = atheris.FuzzedDataProvider(data)
    record = {}
    for _ in range(fdp.ConsumeIntInRange(0, 6)):
        record[fdp.PickValueInList(list(KEYS))] = _value(fdp)
    meta = {k: _value(fdp) for k in ("artist_name", "track_name", "additional_info")}
    record.setdefault("track_metadata", meta)
    for parse in (parsers.listenbrainz, parsers.spotify, parsers.lastfm):
        try:
            parse(record)
        except ValueError:
            continue
