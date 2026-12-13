"""Title normalisation used to match works across stores and sources."""

import re
import unicodedata

# Edition words that do not change which work something is.
_EDITIONS = re.compile(
    r"\b(game of the year|goty|definitive|complete|deluxe|ultimate|"
    r"gold|standard|director'?s cut|remastered|enhanced|edition)\b"
)


def normalize_title(title):
    """Return a comparable title: no case, accents, marks or edition words."""
    text = unicodedata.normalize("NFKD", re.sub(r"[™®©]", "", title or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = text.replace("&", " and ")
    text = _EDITIONS.sub(" ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()
