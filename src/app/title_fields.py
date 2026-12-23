"""Everything a card or title page shows that the track form itself does not hold.

The add and edit screens post these next to the normal media fields. Only values
that differ from what is stored are written, so an untouched form changes nothing.
"""

from datetime import date

from django import forms
from django.contrib import messages
from django.utils import timezone
from django.utils.translation import gettext as _

from app import platforms, title_notes
from app.entry_edit import shared
from app.models import MediaTypes, TitleNote
from catalog.backfill import KIND, work_for_item
from catalog.models import Work
from ledger.models import Fit
from ownership.models import Entitlement, Possession
from social import access, privacy
from social.models import EntryShare

FORMATS = ["Anime", "Movie", "OVA", "ONA", "Special", "Music"]
HELD_AS = [
    "Disc",
    "Cartridge",
    "Book",
    "Digital",
    "Steam",
    "GOG",
    "Epic",
    "PlayStation Store",
    "Xbox",
    "Nintendo eShop",
]


def _keys(packed):
    return [k for k in packed.strip(",").split(",") if k in platforms.OS_LABEL]


def _shares(user, work):
    """Return the "who can see this" rows, also before the work exists."""
    if work:
        return privacy.form_rows(user, work)
    shown = privacy.choices(user)
    return [
        {
            "field": field,
            "label": label,
            "value": "",
            "choices": [
                ("", "Default (public pages)" if i == 0 else "Same as entry"),
                ("private", "Only me"),
                *shown,
            ],
        }
        for i, (field, label) in enumerate(EntryShare.Field.choices)
    ]


def context(user, item, media_type, provider_platforms=()):
    """Return what the extra inputs show. `item` is None for a title not stored yet."""
    work = Work.objects.filter(item=item).first() if item else None
    data = {
        "shared_ok": not item or user.is_superuser or not shared(item, user),
        "add_name": item is None or not item.custom_title,
        "cover": item.custom_image if item else "",
        "held_as": HELD_AS,
    }
    if media_type == MediaTypes.GAME.value:
        chosen = _keys(item.oses) if item else []
        if not (item and item.oses):
            chosen = platforms.buckets(provider_platforms or [])
        data["os_choices"] = platforms.OS_CHOICES
        data["os_chosen"] = chosen
        data["os_was"] = ",".join(chosen)
        data["hidden"] = bool(
            item and user.game_set.filter(item=item, hidden=True).exists()
        )
    if media_type == MediaTypes.ANIME.value:
        current = item.format if item else ""
        extra = [current] if current and current not in FORMATS else []
        data["formats"] = [*FORMATS, *extra]
        data["format"] = current
    if media_type in KIND:
        released = work.first_release_date if work else None
        data["has_work"] = True
        data["year"] = released.year if released else ""
        data["shares"] = _shares(user, work)
        data["moods"] = Fit.MOODS
        fit = Fit.objects.filter(user=user, work=work).first() if work else None
        data["mood_chosen"] = fit.moods if fit else []
        if work:
            held = {"user": user, "work": work}
            data["held"] = [
                (f"p{p.pk}", p.form)
                for p in Possession.objects.filter(**held, disposed_on=None)
            ] + [
                (f"e{e.pk}", e.store)
                for e in Entitlement.objects.filter(
                    **held, status=Entitlement.Status.ACTIVE
                )
            ]
    note = TitleNote.objects.filter(user=user, item=item).first() if item else None
    data["paces"] = TitleNote.PACES
    data["pace"] = note.pace if note else ""
    data["warnings"] = note.warnings if note else ""
    data["show_warnings"] = title_notes.prefs(user).content_warnings
    return data


def apply(request, item):
    """Store the posted extras of `item`, which the user now tracks."""
    post = request.POST
    if "extras" not in post:
        return
    if request.user.is_superuser or not shared(item, request.user):
        _shared_fields(request, item)
    if item.media_type == MediaTypes.GAME.value and "hidden_was" in post:
        hidden = "hidden" in post
        for game in request.user.game_set.filter(item=item).exclude(hidden=hidden):
            game.hidden = hidden
            game.save(update_fields=["hidden"])
    _note(request.user, item, post)
    if item.media_type in KIND:
        _work_fields(request, item)


def _shared_fields(request, item):
    """Change what every tracker of this title sees: name, platforms, cover, format."""
    post, changed = request.POST, []
    name = post.get("custom_name", "").strip()
    if name and name != item.title:
        item.custom_title = item.title = name
        changed += ["custom_title", "title"]
        Work.objects.filter(item=item).update(title=name)
    if item.media_type == MediaTypes.GAME.value and "os_was" in post:
        chosen = [k for k, _label in platforms.OS_CHOICES if k in post.getlist("os")]
        edited = ",".join(chosen) != post["os_was"]
        if edited or (chosen and not item.oses):
            # "," says "none, on purpose", so the platform backfill leaves it alone
            item.oses = platforms.pack(chosen) or ","
            changed.append("oses")
    if item.media_type == MediaTypes.ANIME.value and "format" in post:
        value = post["format"][:30]
        if value != item.format:
            item.format = value
            changed.append("format")
    if "cover" in post and post["cover"].strip() != item.custom_image:
        changed += _cover(request, item, post["cover"].strip())
    if changed:
        item.save(update_fields=changed)


def _cover(request, item, url):
    """Keep the chosen cover over every sync; empty gives the provider's back."""
    if url:
        try:
            url = forms.URLField(assume_scheme="https").clean(url)
        except forms.ValidationError:
            messages.error(request, _("The cover has to be a web address."))
            return []
    else:
        messages.info(request, _("The original cover returns at the next sync."))
    item.custom_image = url
    if url:
        item.image = url
    Work.objects.filter(item=item).update(image=url)
    return ["custom_image", "image"]


def _note(user, item, post):
    values = {}
    if "pace" in post and post["pace"] in {"", *dict(TitleNote.PACES)}:
        values["pace"] = post["pace"]
    if "warnings" in post:
        values["warnings"] = post["warnings"].strip()[:300]
    note = TitleNote.objects.filter(user=user, item=item).first()
    if any(v != getattr(note, k, "") for k, v in values.items()):
        TitleNote.objects.update_or_create(user=user, item=item, defaults=values)


def _work_fields(request, item):
    """Year, copies held, moods and visibility hang on the catalog work."""
    work = work_for_item(item)
    _year(request, item, work)
    _copies(request.user, work, request.POST)
    _moods(request.user, work, request.POST)
    _visibility(request, work)


def _year(request, item, work):
    user, post = request.user, request.POST
    year = post.get("year", "").strip()
    current = work.first_release_date
    if "year" not in post or year == str(current.year if current else ""):
        return
    if not (user.is_superuser or not shared(item, user)):
        return
    if not year:
        work.first_release_date = None
    elif year.isdecimal() and 1800 <= int(year) <= 2200:  # noqa: PLR2004
        work.first_release_date = date(int(year), 1, 1)
    else:
        messages.error(request, _("Give the year as four digits."))
        return
    work.save(update_fields=["first_release_date"])


def _copies(user, work, post):
    if form := post.get("held_add", "").strip()[:40]:
        Possession.objects.get_or_create(
            user=user, work=work, form=form, disposed_on=None
        )
    for value in post.getlist("held_remove"):
        kind, pk = value[:1], value[1:]
        if not pk.isdecimal():
            continue
        mine = {"pk": pk, "user": user, "work": work}
        if kind == "p":
            Possession.objects.filter(**mine).update(disposed_on=timezone.localdate())
        elif kind == "e":
            Entitlement.objects.filter(**mine).update(status=Entitlement.Status.REVOKED)


def _moods(user, work, post):
    if "mood_was" not in post:
        return
    moods = [m for m in Fit.MOODS if m in post.getlist("mood")]
    fit = Fit.objects.filter(user=user, work=work).first()
    if moods != [m for m in Fit.MOODS if m in (fit.moods if fit else [])]:
        Fit.objects.update_or_create(user=user, work=work, defaults={"moods": moods})


def _visibility(request, work):
    user, post = request.user, request.POST
    rows = {row["field"]: row["value"] for row in privacy.form_rows(user, work)}
    for field, old in rows.items():
        new = post.get(f"share_{field}")
        if new is None or new == old:
            continue
        try:
            privacy.set_entry(user, work, field, *privacy.parse_choice(new))
        except access.Denied as error:
            messages.error(request, str(error))
