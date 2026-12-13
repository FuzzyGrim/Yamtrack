"""Title normalisation used to match works across stores and sources."""

import re
import unicodedata

# Edition words that do not change which work something is.
_EDITIONS = re.compile(
    r"\b(game of the year|goty|definitive|complete|deluxe|ultimate|"
    r"gold|standard|director'?s cut|remastered|enhanced|edition)\b"
)
_MARKS = re.compile("[\N{TRADE MARK SIGN}\N{REGISTERED SIGN}\N{COPYRIGHT SIGN}]")
_LATIN_LIMIT = 0x250


def _fold(char):
    """Drop accents from Latin letters only, so kana and kanji stay intact."""
    if ord(char) >= _LATIN_LIMIT:
        return char
    decomposed = unicodedata.normalize("NFKD", char)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def fold_text(text):
    """Return text without case, accents, marks or punctuation, keeping any script."""
    text = _MARKS.sub("", text or "")
    text = unicodedata.normalize("NFKC", "".join(_fold(c) for c in text)).casefold()
    text = text.replace("&", " and ")
    return re.sub(r"[\W_]+", " ", text).strip()


def normalize_title(title):
    """Return a comparable title: no case, accents, marks or edition words."""
    text = _EDITIONS.sub(" ", fold_text(title))
    return re.sub(r"\s+", " ", text).strip()
