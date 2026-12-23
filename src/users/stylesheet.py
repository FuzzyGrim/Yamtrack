"""The custom stylesheet for public pages: an allowlist, not a blocklist.

Rules are ``selector { property: value; }`` only. No at-rules, quotes, comments,
escapes, attribute selectors, sibling combinators or external loads, and every
selector is scoped under the profile's content box, so a stylesheet can neither
run script nor restyle the rest of the page.
"""

import re
import string

MAX_LENGTH = 10_000
# Starting points for the public page; each must pass scope() (a test checks).
PRESETS = (
    (
        "Paper",
        (
            "* { font-family: Georgia, serif; }\n"
            "h1, h2 { color: #f5deb3; }\na { color: #e9c46a; }"
        ),
    ),
    (
        "Terminal",
        (
            "* { font-family: monospace; }\n"
            "h1, h2, h3 { color: #39ff14; }\na { color: #7cfc9a; }"
        ),
    ),
    (
        "Ocean",
        (
            "h1, h2 { color: #7dd3fc; }\na { color: #38bdf8; }\n"
            "img { border-radius: 16px; }"
        ),
    ),
    (
        "Flat",
        (
            "img { border-radius: 0; box-shadow: none; }\n"
            "h1, h2 { text-transform: uppercase; letter-spacing: 2px; }"
        ),
    ),
)
SCOPE = "#ml-profile"

_FORBIDDEN = re.compile(r"[@\\<\[\]\"'/]")
_SELECTOR = re.compile(r"[A-Za-z0-9 .#_\-:>*]+")
_VALUE = re.compile(r"[A-Za-z0-9 #%.,()+*!\-\n\t]+")
_PROPERTY = re.compile(
    r"--[a-z0-9-]+|color|background(-color|-image)?|opacity|display|gap"
    r"|border(-(top|right|bottom|left))?(-(color|width|style|radius))?"
    r"|border(-(top|bottom)-(left|right))?-radius|box-shadow|text-shadow"
    r"|font(-(family|size|weight|style))?|text-(align|transform|decoration)"
    r"|letter-spacing|line-height|(margin|padding)(-(top|right|bottom|left))?"
    r"|(max-|min-)?(width|height)"
)
_FUNCTIONS = {
    "",
    "rgb",
    "rgba",
    "hsl",
    "hsla",
    "var",
    "calc",
    "min",
    "max",
    "clamp",
    "linear-gradient",
    "radial-gradient",
}


def _value_ok(value):
    if not _VALUE.fullmatch(value):
        return False
    depth = 0
    parts = re.split(r"([()])", value)
    for before, paren in zip(parts[::2], parts[1::2], strict=False):
        name = before[len(before.rstrip(string.ascii_letters + "-")) :]
        if paren == "(":
            if name.lower() not in _FUNCTIONS:
                return False
            depth += 1
        else:
            depth -= 1
        if depth < 0:
            return False
    return depth == 0


def _selector(raw):
    parts = [" ".join(p.split()) for p in raw.split(",")]
    if not all(p and _SELECTOR.fullmatch(p) for p in parts):
        msg = f"Selector not allowed: {raw.strip()[:60]}"
        raise ValueError(msg)
    return ", ".join(f"{SCOPE} {p}" for p in parts)


def _declarations(raw):
    out = []
    for declaration in filter(str.strip, raw.split(";")):
        prop, sep, value = declaration.partition(":")
        prop, value = prop.strip().lower(), " ".join(value.split())
        if not sep or not _PROPERTY.fullmatch(prop) or not _value_ok(value):
            msg = f"Declaration not allowed: {declaration.strip()[:60]}"
            raise ValueError(msg)
        out.append(f"{prop}: {value};")
    return " ".join(out)


def scope(css):
    """Return the stylesheet rebuilt and scoped; raise ValueError on anything else."""
    css = css.strip()
    if len(css) > MAX_LENGTH:
        msg = f"Stylesheet is longer than {MAX_LENGTH} characters"
        raise ValueError(msg)
    if _FORBIDDEN.search(css):
        msg = "These are not allowed: @ \\ < [ ] / and quotes"
        raise ValueError(msg)
    *blocks, tail = css.split("}")
    rules = []
    for block in blocks:
        selector, brace, body = block.partition("{")
        if not brace or "{" in body:
            break
        rules.append(f"{_selector(selector)} {{ {_declarations(body)} }}")
    if len(rules) < len(blocks) or tail.strip():
        msg = "Write rules as: selector { property: value; }"
        raise ValueError(msg)
    return "\n".join(rules)
