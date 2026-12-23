"""Show and read ratings on the scale a user chose.

Ratings are stored on 0 to 10. A scale is only a view of that number, so switching
scales never changes what is stored.
"""

from decimal import ROUND_HALF_UP, Decimal

FIVE = "5"
TEN = "10"
TEN_DECIMAL = "10d"
HUNDRED = "100"
THUMBS = "thumbs"
SCALES = (FIVE, TEN, TEN_DECIMAL, HUNDRED, THUMBS)

THUMB_TEXT = {0: "-", 1: "+", 2: "++"}  # down, up, double up
STAR = chr(0x2605)
HALF = chr(0xBD)


def _round(value, step):
    """Round value to the nearest multiple of step, halves going up."""
    step = Decimal(str(step))
    return (Decimal(str(value)) / step).quantize(
        Decimal(1), rounding=ROUND_HALF_UP
    ) * step


def duration(minutes, unit="hm"):
    """Return minutes as text in the unit a user chose: hm, h or d."""
    minutes = int(minutes)
    if unit == "h":
        return f"{minutes / 60:.1f} h"
    hours, mins = divmod(minutes, 60)
    if unit == "d" and hours >= 24:  # noqa: PLR2004
        days, hours = divmod(hours, 24)
        return f"{days}d {hours}h {mins:02d}min"
    return f"{hours}h {mins:02d}min" if hours else f"{mins}min"


def thumb_level(score):
    """Return 0 (down), 1 (up) or 2 (double up) for a 0 to 10 score."""
    score = Decimal(str(score))
    if score < Decimal(4):
        return 0
    return 1 if score < Decimal(8) else 2


def display(score, scale=TEN):
    """Return text for a 0 to 10 score on a scale, or an empty string."""
    if score is None:
        return ""
    score = Decimal(str(score))
    if scale == FIVE:
        stars = _round(score / 2, "0.5")
        return f"{stars.normalize():f}"
    if scale == HUNDRED:
        return str(int(_round(score * 10, 1)))
    if scale == TEN_DECIMAL:
        return f"{_round(score, '0.1'):.1f}"
    if scale == THUMBS:
        return THUMB_TEXT[thumb_level(score)]
    return str(int(_round(score, 1)))


def stars(score):
    """Return star glyphs for a 0 to 10 score, with a half for a half star."""
    if score is None:
        return ""
    value = _round(Decimal(str(score)) / 2, "0.5")
    full = int(value)
    return STAR * full + (HALF if value - full else "")


def unit(scale=TEN):
    """Return the suffix that names the scale: /5, /10, /100 or nothing."""
    return {FIVE: "/5", HUNDRED: "/100", THUMBS: ""}.get(scale, "/10")


def labelled(score, scale=None):
    """Return a score with its unit, such as 4/5; 10 scales keep the stored digits."""
    if score is None:
        return ""
    if scale in (None, TEN, TEN_DECIMAL):
        return f"{score}/10"
    return f"{display(score, scale)}{unit(scale)}"


def rating_choices(scale):
    """Return (stored score, posted value, label) for every half-star step."""
    return [(Decimal(n), str(n / 2), labelled(Decimal(n), scale)) for n in range(1, 11)]


def converts(scale):
    """Return True when typed input on a scale differs from the stored 0 to 10."""
    return scale in (FIVE, HUNDRED, THUMBS)


def top(scale=TEN):
    """Return the highest number that can be typed on a scale."""
    return {FIVE: 5, HUNDRED: 100}.get(scale, 10)


def typed_text(score, scale=TEN):
    """Return the text a rating input is filled with for a stored 0 to 10 score."""
    if score in (None, ""):
        return ""
    return display(score, scale) if converts(scale) else f"{score}"


def typed_score(raw, scale=TEN, stored=None):
    """Return the stored 0 to 10 score for typed text, or None when not valid.

    An unchanged input keeps the stored number, so saving never rounds it.
    """
    raw = (raw or "").strip()
    if stored is not None and raw == typed_text(stored, scale):
        return stored
    try:
        score = to_stored(raw, scale).quantize(Decimal("0.1"))
    except (ValueError, ArithmeticError):
        return None
    return score if 0 <= score <= Decimal(10) else None


def typed_hint(scale=TEN):
    """Return the placeholder of a rating input on a scale."""
    return "- + ++" if scale == THUMBS else f"0-{top(scale)}"


def to_stored(value, scale=TEN):
    """Return the 0 to 10 number for something typed on a scale.

    Raises ValueError when the text is not valid on that scale.
    """
    if scale == THUMBS:
        levels = {"-": 2, "+": 6, "++": 10}
        if value not in levels:
            msg = "Use -, + or ++"
            raise ValueError(msg)
        return Decimal(levels[value])
    number = Decimal(str(value))
    top = {FIVE: 5, HUNDRED: 100}.get(scale, 10)
    if number < 0 or number > top:
        msg = f"Rating must be between 0 and {top}"
        raise ValueError(msg)
    return number * 10 / Decimal(top)
