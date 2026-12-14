"""Review text: escape everything, then allow bold, italic, links and quotes only."""

# ruff: noqa: E501

import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
ITALIC = re.compile(
    r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])"
    r"|(?<![_\w])_(?!\s)(.+?)(?<!\s)_(?![_\w])"
)
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
LINK_HTML = '<a href="{}" rel="nofollow noopener" class="text-indigo-400 hover:underline">{}</a>'
QUOTE = (
    '<blockquote class="border-l-2 border-gray-500 pl-3 text-gray-400">{}</blockquote>'
)


def _inline(text):
    text = LINK.sub(lambda m: LINK_HTML.format(m.group(2), m.group(1)), text)
    text = BOLD.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", text)
    return ITALIC.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", text)


def render(text):
    """Return safe HTML for a review."""
    blocks = []
    for para in escape(text or "").replace("\r\n", "\n").split("\n\n"):
        lines = para.split("\n")
        if all(line.startswith("&gt;") for line in lines if line):
            quote = "<br>".join(_inline(line[4:].strip()) for line in lines)
            blocks.append(QUOTE.format(quote))
        elif para.strip():
            blocks.append("<p>" + "<br>".join(_inline(line) for line in lines) + "</p>")
    return mark_safe("\n".join(blocks))  # noqa: S308
