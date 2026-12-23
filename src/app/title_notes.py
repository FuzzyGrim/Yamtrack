"""Pace, content warnings and title language: your own notes on a title."""

from django.contrib.auth.decorators import login_required
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from app import helpers
from app.entry_edit import _own
from app.models import Item, TitleNote, ViewPrefs
from ledger.models import Fit


def prefs(user):
    """Return the user's display choices, unsaved defaults when there are none."""
    if not user or not user.is_authenticated:
        return ViewPrefs()
    try:
        return user.view_prefs
    except ViewPrefs.DoesNotExist:
        return ViewPrefs(user_id=user.pk)


def shown_title(item, user, fallback):
    """Return the title in the user's language; a name they typed always wins."""
    lang = prefs(user).title_language
    if not lang or getattr(item, "custom_title", ""):
        return fallback
    return (getattr(item, "alt_titles", None) or {}).get(lang) or fallback


def remember_titles(source, media_type, media_id, metadata):
    """Keep the provider's other titles on the items of this title."""
    titles = {k: v for k, v in (metadata.get("alt_titles") or {}).items() if v}
    if titles:
        Item.objects.filter(
            source=source, media_type=media_type, media_id=str(media_id)
        ).update(alt_titles=titles)


def _mood_items(user, mood):
    # moods is a JSON list; a quoted substring match works on every database
    return Fit.objects.filter(user=user, moods__icontains=f'"{mood}"').values(
        "work__item_id"
    )


def filter_list(user, params, queryset):
    """Filter your own list by pace and mood. Returns (queryset, active)."""
    active = {}
    pace, mood = params.get("pace", ""), params.get("mood", "")
    if pace in dict(TitleNote.PACES):
        notes = TitleNote.objects.filter(user=user, pace=pace)
        queryset = queryset.filter(item_id__in=notes.values("item_id"))
        active["pace"] = pace
    if mood in Fit.MOODS:
        queryset = queryset.filter(item_id__in=_mood_items(user, mood))
        active["mood"] = mood
    return queryset, active


def choices(user):
    """Return (key, label, choices) for the filters the user has something for."""
    out = []
    if TitleNote.objects.filter(user=user).exclude(pace="").exists():
        out.append(("pace", _("Pace"), TitleNote.PACES))
    if Fit.objects.filter(user=user).exclude(moods=[]).exists():
        out.append(("mood", _("Mood"), [(m, m.capitalize()) for m in Fit.MOODS]))
    return out


def attach(user, entries):
    """Put pace, mood and, if opted in, warnings on each list entry."""
    ids = [e.item_id for e in entries]
    notes = {n.item_id: n for n in TitleNote.objects.filter(user=user, item__in=ids)}
    moods = dict(
        Fit.objects.filter(user=user, work__item_id__in=ids).values_list(
            "work__item_id", "moods"
        )
    )
    warn = prefs(user).content_warnings
    for entry in entries:
        note = notes.get(entry.item_id)
        tags = [note.get_pace_display()] if note and note.pace else []
        entry.tags = tags + [m.capitalize() for m in moods.get(entry.item_id) or []]
        entry.warnings = note.warnings if note and warn else ""


@login_required
@require_POST
def save(request):
    """Save pace and warnings of one tracked title."""
    item = _own(request)
    values = {}
    pace = request.POST.get("pace")
    if pace is not None and (not pace or pace in dict(TitleNote.PACES)):
        values["pace"] = pace
    if "warnings" in request.POST:
        values["warnings"] = request.POST["warnings"].strip()[:300]
    TitleNote.objects.update_or_create(user=request.user, item=item, defaults=values)
    return helpers.redirect_back(request)


@login_required
@require_POST
def set_prefs(request):
    """Save the title language and the content warning opt-in."""
    language = request.POST.get("title_language", "")
    ViewPrefs.objects.update_or_create(
        user=request.user,
        defaults={
            "title_language": language if language in dict(ViewPrefs.LANGUAGES) else "",
            "content_warnings": bool(request.POST.get("content_warnings")),
        },
    )
    return helpers.redirect_back(request)
