"""Draw the 1:1 share card: cover, big stars and a big comment, as a PNG."""

import io
import logging
import math
import re
from bisect import bisect_right
from contextvars import ContextVar
from decimal import Decimal
from pathlib import Path

import requests
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from app import formatters
from users.models import CardFontChoices

logger = logging.getLogger(__name__)

SIZE = 1080
STORY_TOP = 250  # Instagram covers the top (profile, name) and bottom (reply bar)
STORY_BOTTOM = 330
SQUARE_MIN = 22  # smallest comment size a 1:1 card accepts before using 9:16
MAX_EXTRA = 5000  # a long comment may make the card this much taller
STORY_HEIGHT = 1920  # 9:16, the same card centred on a taller background
MARGIN = 64
FONTS = Path(__file__).resolve().parent.parent / "static" / "fonts"
FONT_CHOICES = dict(CardFontChoices.choices)
# one file holds every weight; "sans" is Noto's three static files
VARIABLE_FONTS = {
    "serif": "Lora",
    "elegant": "PlayfairDisplay",
    "hand": "Caveat",
    "mono": "JetBrainsMono",
    "condensed": "Oswald",
}
WEIGHTS = {"Regular": 400, "Bold": 700, "ExtraBold": 800}
_FAMILY = ContextVar("card_font", default="sans")
# The card with lyrics and your words: both panels, inside what Instagram leaves free
ASIDE_TOP, ASIDE_BOTTOM, ASIDE_GAP = 220, 250, 24
LYRIC_SIZES = (46, 28)  # stays at 46 unless the picked lines cannot fit
ASIDE_SIZES = (40, 24)  # your words: smaller than the lyrics, sized to their length
INK, ASIDE_INK = (255, 255, 255), (214, 219, 228)
GOLD = (255, 196, 40, 255)
STARS = 5
DIM = (255, 255, 255, 50)
GREY = (170, 176, 184)
SPOILER = (96, 104, 118)
ELLIPSIS, BULLET, DOT = chr(0x2026), chr(0x2022), chr(0xB7)
SUFFIX = {
    formatters.TEN: "/10",
    formatters.TEN_DECIMAL: "/10",
    formatters.FIVE: "/5",
    formatters.HUNDRED: "/100",
}
MAX_COVER_BYTES = 8_000_000


IDENTITY = {"id", "username", "user name", "account name", "account", "player id"}
FACTS_ROW = 46
PLAYTIME = {"time played", "hours", "hours played", "playtime", "play time"}
CJK_RANGES = ((0x1100, 0x11FF), (0x2E80, 0x9FFF), (0xAC00, 0xD7AF), (0xFF00, 0xFFEF))


def _has_cjk(text):
    return any(lo <= ord(c) <= hi for c in text for lo, hi in CJK_RANGES)


def _font(name, size, text=""):
    """Return the chosen font, or the CJK subset for Japanese or Korean text."""
    if _has_cjk(text):
        return ImageFont.truetype(str(FONTS / "NotoSansCJK-SemiBold-subset.otf"), size)
    chosen = _FAMILY.get()
    family = VARIABLE_FONTS.get(chosen)
    if family:
        if chosen == "hand":
            size = round(size * 1.2)  # Caveat draws much smaller than the others
        font = ImageFont.truetype(str(FONTS / f"{family}.ttf"), size)
        axis = font.get_variation_axes()[0]
        weight = min(max(WEIGHTS[name], axis["minimum"]), axis["maximum"])
        font.set_variation_by_axes([weight])
        return font
    return ImageFont.truetype(str(FONTS / f"NotoSans-{name}.ttf"), size)


def _plain(text):
    """Turn the Markdown of a comment into plain paragraphs."""
    text = re.sub(r"```[\s\S]*?```", "", str(text or "").replace("\r", ""))
    text = re.sub(r"!?\[([^\[\]]*)\]\([^()]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}(#{1,6}|>)\s?", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*+]\s+", BULLET + " ", text, flags=re.MULTILINE)
    text = re.sub(r"(\*\*|__|\*|`)", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _tokens(para):
    """Split into (word, mask) pairs; mask has one 1 per ||hidden|| character.

    A lone || stays text. Punctuation outside the tags keeps its mask of 0, so it
    stays visible and sits exactly where it does in the revealed text.
    """
    parts = para.split("||")
    pairs = (len(parts) - 1) // 2
    if pairs == 0:
        segs = [(para, False)]
    else:
        segs = [(parts[0], False)]
        for i in range(1, 2 * pairs, 2):
            segs += [(parts[i], True), (parts[i + 1], False)]
        tail = "".join("||" + p for p in parts[2 * pairs + 1 :])
        segs += [(tail, False)] if tail else []
    text = "".join(s for s, _ in segs)
    mask = "".join(("1" if h else "0") * len(s) for s, h in segs)
    return [(m.group(), mask[m.start() : m.end()]) for m in re.finditer(r"[^ ]+", text)]


def _width(draw, tokens, font):
    space = draw.textlength(" ", font=font)
    return sum(draw.textlength(w, font=font) for w, _ in tokens) + space * max(
        len(tokens) - 1, 0
    )


def _wrap(draw, text, font, width):
    """Split text into lines of (word, hidden) no wider than width."""
    lines = []
    for para in text.split("\n"):
        line = []
        for token in _tokens(para):
            if _width(draw, [*line, token], font) <= width:
                line.append(token)
                continue
            if line:
                lines.append(line)
            rest, mask = token
            while draw.textlength(rest, font=font) > width:  # CJK or a huge word
                # halve towards the longest fit: a long run has no spaces to use
                cut = max(
                    bisect_right(
                        range(1, len(rest)),
                        width,
                        key=lambda n: draw.textlength(rest[:n], font=font),
                    ),
                    1,
                )
                lines.append([(rest[:cut], mask[:cut])])
                rest, mask = rest[cut:], mask[cut:]
            line = [(rest, mask)]
        lines.append(line)
    return lines


def _fit(draw, text, name, box, sizes, spacing=1.28, *, grow=0):
    """Return (font, lines, size) at the biggest size whose wrapped text fits.

    At the smallest size the text may still run up to grow pixels past the box;
    only beyond that is it cut with an ellipsis.
    """
    (width, height), (biggest, smallest) = box, sizes
    for size in range(biggest, smallest - 1, -2):
        font = _font(name, size, text)
        lines = _wrap(draw, text, font, width)
        if len(lines) * size * spacing <= height:
            return font, lines, size
    font = _font(name, smallest, text)
    room = max(int((height + grow) // (smallest * spacing)), 1)
    lines = _wrap(draw, text, font, width)
    if len(lines) <= room:
        return font, lines, smallest
    lines = lines[:room]
    last = lines[-1]
    while last and _width(draw, [*last, (ELLIPSIS, "")], font) > width:
        last.pop()
    last.append((ELLIPSIS, "0" * len(ELLIPSIS)))
    return font, lines, smallest


def _draw_line(draw, xy, line, font, size, *, reveal=False, ink=INK):
    """Draw words; hidden characters become grey bars (or plain text if reveal).

    Text and bars share one layout, so revealing a spoiler moves nothing.
    """
    x, y = xy
    space = draw.textlength(" ", font=font)
    spans, joined = [], False  # bars as [x0, x1]; joined: previous word ended hidden
    for word, mask in line:
        i = 0
        while i < len(word):
            j = i
            while j < len(word) and mask[j] == mask[i]:
                j += 1
            x0 = x + draw.textlength(word[:i], font=font)
            x1 = x + draw.textlength(word[:j], font=font)
            if mask[i] == "1" and not reveal:
                if i == 0 and joined:  # one bar across the space between words
                    spans[-1][1] = x1
                else:
                    spans.append([x0, x1])
            else:
                draw.text((x0, y), word[i:j], font=font, fill=ink)
            i = j
        joined = mask[-1:] == "1"
        x += draw.textlength(word, font=font) + space
    for x0, x1 in spans:
        draw.rounded_rectangle(
            (x0, y + size * 0.2, x1, y + size * 1.02), size * 0.18, fill=SPOILER
        )


def _fetch_cover(url):
    """Download the cover; None when it is missing or unreadable."""
    if not str(url).startswith(("http://", "https://")):
        return None
    try:
        response = requests.get(url, timeout=8, stream=True)
        response.raise_for_status()
        data = response.raw.read(MAX_COVER_BYTES + 1, decode_content=True)
        if len(data) > MAX_COVER_BYTES:
            return None
        return Image.open(io.BytesIO(data)).convert("RGB")
    except (requests.RequestException, OSError, ValueError):
        logger.warning("Share card: cover not usable: %s", url)
        return None


def _background(cover, height=SIZE):
    """Blurred, darkened cover filling SIZE wide and height tall."""
    if cover is None:
        return Image.new("RGB", (SIZE, height), (31, 35, 40))
    scale = max(SIZE / cover.width, height / cover.height)
    big = cover.resize(
        (math.ceil(cover.width * scale), math.ceil(cover.height * scale))
    )
    left, top = (big.width - SIZE) // 2, (big.height - height) // 2
    big = big.crop((left, top, left + SIZE, top + height)).filter(
        ImageFilter.GaussianBlur(40)
    )
    return ImageEnhance.Brightness(big).enhance(0.3)


def _contain(size, box):
    """Return size scaled to fit inside box, keeping its proportions."""
    scale = min(box[0] / size[0], box[1] / size[1])
    return max(round(size[0] * scale), 1), max(round(size[1] * scale), 1)


def _rounded_mask(size, radius):
    mask = Image.new("L", (size[0] * 4, size[1] * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, mask.width - 1, mask.height - 1), radius * 4, fill=255
    )
    return mask.resize(size, Image.Resampling.LANCZOS)


def _star_points(cx, cy, outer):
    inner = outer * 0.42
    return [
        (
            cx + (outer if i % 2 == 0 else inner) * math.sin(i * math.pi / 5),
            cy - (outer if i % 2 == 0 else inner) * math.cos(i * math.pi / 5),
        )
        for i in range(10)
    ]


def _stars(score, size):
    """Five stars filled to score/2 in half steps, drawn smooth at 4x."""
    gap, k = size // 7, 4
    width = STARS * size + (STARS - 1) * gap
    dim = Image.new("RGBA", (width * k, size * k), (0, 0, 0, 0))
    full = Image.new("RGBA", dim.size, (0, 0, 0, 0))
    for i in range(STARS):
        pts = _star_points(
            (i * (size + gap) + size / 2) * k, size * k / 2, size * k / 2
        )
        ImageDraw.Draw(dim).polygon(pts, fill=DIM)
        ImageDraw.Draw(full).polygon(pts, fill=GOLD)
    value = math.floor(float(Decimal(str(score)) / 2) * 2 + 0.5) / 2
    whole = int(value)
    cut = (
        width
        if whole >= STARS
        else whole * (size + gap) + (size / 2 if value > whole else 0)
    )
    mask = Image.new("L", dim.size, 0)
    ImageDraw.Draw(mask).rectangle((0, 0, cut * k, size * k), fill=255)
    dim.paste(full, (0, 0), mask)
    return dim.resize((width, size), Image.Resampling.LANCZOS)


def _part(item):
    """Return " S2" for a season or " S2E5" for an episode, else an empty string."""
    season = getattr(item, "season_number", None)
    if season is None:
        return ""
    episode = getattr(item, "episode_number", None)
    return f" S{season}E{episode}" if episode else f" S{season}"


def filename(media, user, *, spoilers=False, story=False):
    """Return a readable download name such as Title (Year) - 9 of 10.png."""
    item = media.item
    name = re.sub(r'[\\/:*?"<>|]+', " ", item.title).strip() or "card"
    name += _part(item)
    year = getattr(item, "release_year", None)
    if year:
        name += f" ({year})"
    scale = getattr(user, "rating_scale", formatters.TEN)
    scored = media.score is not None and (not user.hide_zero_rating or media.score > 0)
    if scored and scale in SUFFIX:
        name += f" - {formatters.display(media.score, scale)} of {SUFFIX[scale][1:]}"
    if spoilers and "||" in f"{media.notes}{getattr(media, 'aside', '')}":
        name += " (spoilers)"
    if story:
        name += " (story)"
    return f"{name}.png"


def game_facts(media, user):
    """Return the game's account ID/username and play time as short strings."""
    from app.helpers import minutes_to_hhmm  # noqa: PLC0415
    from app.models import GameRecord  # noqa: PLC0415

    rows = GameRecord.objects.filter(
        user=user, item=media.item, kind=GameRecord.Kind.ACCOUNT
    ).order_by("-updated_at")
    fields = [
        (str(n), str(v).strip()) for r in rows for n, v in r.fields if str(v).strip()
    ]
    facts = []
    who = next((f for f in fields if f[0].strip().lower() in IDENTITY), None)
    if who:
        facts.append(f"{who[0]}: {who[1]}")
    minutes = getattr(media, "progress", 0) or 0
    if minutes:
        facts.append("Played " + minutes_to_hhmm(minutes))
    else:
        spent = next((f for f in fields if f[0].strip().lower() in PLAYTIME), None)
        if spent:
            facts.append(f"Played {spent[1]}")
    return facts


def response(request, media, cover=None, *, story=False):
    """Return the card as an inline or ?download=1 PNG response; ?spoilers=show."""
    spoilers = request.GET.get("spoilers") == "show"
    story = story or request.GET.get("ratio") == "story"
    png = render(
        media,
        request.user,
        spoilers=spoilers,
        cover=cover,
        story=story,
        font=request.GET.get("font", ""),
    )
    story = story or Image.open(io.BytesIO(png)).height > SIZE  # long comments grow it
    reply = HttpResponse(png, content_type="image/png")
    reply["Content-Disposition"] = content_disposition_header(
        as_attachment=bool(request.GET.get("download")),
        filename=filename(media, request.user, spoilers=spoilers, story=story),
    )
    reply["Cache-Control"] = "private, no-cache"
    return reply


def render(media, user, *, font="", **options):
    """Return the share card as PNG bytes in the asked or the preferred font."""
    family = font if font in FONT_CHOICES else getattr(user, "card_font", "sans")
    token = _FAMILY.set(family)
    try:
        return _draw_card(media, user, **options)
    finally:
        _FAMILY.reset(token)


def _draw_card(media, user, *, spoilers=False, cover=None, story=False):  # noqa: C901, PLR0912, PLR0915
    """Draw the card; spoilers=True prints them as text."""
    item = media.item
    cover = cover or _fetch_cover(item.image)
    canvas = Image.new("RGBA", (SIZE, STORY_HEIGHT + MAX_EXTRA), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    verbatim = getattr(media, "verbatim", False)
    comment = media.notes if verbatim else _plain(media.notes)
    scale = getattr(user, "rating_scale", formatters.TEN)
    scored = media.score is not None and (not user.hide_zero_rating or media.score > 0)

    cover_w = 280
    size = _contain(cover.size, (cover_w, 420)) if cover is not None else (cover_w, 420)
    cover_h = size[1]  # a square album cover is 280 tall, a poster 420

    left = MARGIN + cover_w + 40
    width = SIZE - MARGIN - left
    title = item.title
    if _part(item):
        title = f"{title} {DOT} {_part(item).strip()}"
    tfont, tlines, tsize = _fit(draw, title, "ExtraBold", (width, 190), (66, 34), 1.15)
    meta = getattr(item, "meta", None) or [
        str(getattr(item, "release_year", "") or ""),
        str(item.media_type).replace("_", " ").title(),
        str(getattr(media, "status", "") or ""),
    ]
    meta_text = f"  {DOT}  ".join(p for p in meta if p)
    text_h = int(len(tlines) * tsize * 1.15) + 14 + 46  # title lines, gap, meta line
    # The header is as tall as its content, so no empty gap sits above the rating.
    base_h = max(cover_h, text_h + 30 + 175 if scored else text_h)
    facts = getattr(media, "card_facts", None)
    if facts is None and item.media_type == "game":
        facts = game_facts(media, user)
    facts_text = f"  {DOT}  ".join(facts or [])
    header_h = base_h + (FACTS_ROW if facts_text else 0)
    pad, step_k, panels = 36, 1.28, []
    aside = getattr(media, "aside", "")
    top, page_h, extra, panel_h = MARGIN, STORY_HEIGHT if story else SIZE, 0, 0
    above = below = MARGIN
    if comment:
        wide = SIZE - 2 * MARGIN - 2 * pad
        head = header_h + 44  # header, then the gap above the panel

        def room(height, tall=None):
            """Height left for comment text on a page of this height."""
            tall = story if tall is None else tall
            above, below = (STORY_TOP, STORY_BOTTOM) if tall else (MARGIN, MARGIN)
            return height - below - 56 - (above + head) - 2 * pad

        if comment and aside:
            story, page_h = True, STORY_HEIGHT
            above, below = ASIDE_TOP, ASIDE_BOTTOM
            free = page_h - above - below - 56 - head - ASIDE_GAP - 4 * pad
            least = 6 * int(ASIDE_SIZES[1] * step_k)  # always room for your words
            font, lines, fsize = _fit(
                draw, comment, "Bold", (wide, free - least), LYRIC_SIZES
            )
            height = len(lines) * int(fsize * step_k)
            panels = [(font, lines, fsize, height + 2 * pad, (0, 0, 0, 120), INK)]
            font, lines, fsize = _fit(
                draw, aside, "Regular", (wide, free - height), ASIDE_SIZES
            )
            height = len(lines) * int(fsize * step_k)
            panels.append(
                (font, lines, fsize, height + 2 * pad, (255, 255, 255, 30), ASIDE_INK)
            )
            panel_h = sum(panel[3] for panel in panels) + ASIDE_GAP
        else:
            font, lines, fsize = _fit(
                draw,
                comment,
                "Bold",
                (wide, room(SIZE, tall=False)),
                (150, SQUARE_MIN),
                grow=MAX_EXTRA,
            )
            if len(lines) * int(fsize * step_k) > room(SIZE, tall=False):
                story = True  # 1:1 would only squeeze further: take the tall page
            page_h = STORY_HEIGHT if story else SIZE
            if story:  # the extra height lets the same text run bigger than in 1:1
                font, lines, fsize = _fit(
                    draw,
                    comment,
                    "Bold",
                    (wide, room(page_h)),
                    (150, 20),
                    grow=MAX_EXTRA,
                )
            above, below = (STORY_TOP, STORY_BOTTOM) if story else (MARGIN, MARGIN)
            needed = len(lines) * int(fsize * step_k)
            # Never shorter than the 1:1 panel, so short comments match it.
            panel_h = max(needed, room(SIZE, tall=False)) + 2 * pad
            panels = [(font, lines, fsize, panel_h, (0, 0, 0, 120), INK)]
        extra = max(0, above + head + panel_h + 56 + below - page_h)
        # The block (art, title, comment) sits in the middle of the safe area: the
        # longer the comment, the higher the art rises, until the comment reaches the
        # bottom.
        spare = page_h + extra - below - 56 - (above + head + panel_h)
        top = above + max(0, spare // 2)
    else:
        top = (page_h - header_h) // 2 - 30
        if story:
            below = STORY_BOTTOM

    if cover is not None:  # keep the cover's own shape
        thumb = cover.resize(size, Image.Resampling.LANCZOS).convert("RGBA")
        canvas.paste(thumb, (MARGIN, top), _rounded_mask(size, 22))
    else:
        draw.rounded_rectangle(
            (MARGIN, top, MARGIN + cover_w, top + cover_h), 22, fill=(62, 69, 77)
        )
    y = top
    for line in tlines:
        _draw_line(draw, (left, y), line, tfont, tsize)
        y += int(tsize * 1.15)
    draw.text(
        (left, y + 14),
        meta_text,
        font=_font("Regular", 30, meta_text),
        fill=(190, 196, 204),
    )
    if scored:
        y = top + base_h - 175
        canvas.alpha_composite(_stars(media.score, 70), (left, y))
        label = formatters.display(media.score, scale) + SUFFIX.get(scale, "")
        draw.text((left, y + 80), label, font=_font("ExtraBold", 84), fill=GOLD)

    if facts_text:  # ID or username, play time: one line above the comment
        ffont = _font("Bold", 22, facts_text)
        for size in range(34, 21, -2):
            ffont = _font("Bold", size, facts_text)
            if draw.textlength(facts_text, font=ffont) <= SIZE - 2 * MARGIN:
                break
        draw.text(
            (MARGIN, top + base_h + 12), facts_text, font=ffont, fill=(214, 219, 226)
        )

    edge = top + header_h + 44
    for font, lines, fsize, height, fill, ink in panels:
        panel = Image.new("RGBA", (SIZE - 2 * MARGIN, height), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle(
            (0, 0, panel.width - 1, panel.height - 1), 28, fill=fill
        )
        canvas.alpha_composite(panel, (MARGIN, edge))
        step = int(fsize * step_k)
        y = edge + pad + max(0, (height - 2 * pad - len(lines) * step) // 2)
        for line in lines:
            _draw_line(
                draw,
                (MARGIN + pad, y),
                line,
                font,
                fsize,
                reveal=spoilers,
                ink=ink,
            )
            y += step
        edge += height + ASIDE_GAP

    foot, fy = _font("Regular", 28, user.username), page_h + extra - below - 30
    draw.text(
        (MARGIN, fy), f"@{user.username}  {DOT}  MediaLedger", font=foot, fill=GREY
    )
    when = media.end_date or getattr(media, "start_date", None)
    if when:
        text = when.strftime("%d %b %Y")
        draw.text(
            (SIZE - MARGIN - draw.textlength(text, font=foot), fy),
            text,
            font=foot,
            fill=GREY,
        )
    out = io.BytesIO()
    height = page_h + extra
    page = _background(cover, height).convert("RGBA")
    page.alpha_composite(canvas.crop((0, 0, SIZE, height)))
    page.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()
