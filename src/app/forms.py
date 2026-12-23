import math
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django import forms
from django.conf import settings
from django.forms.models import model_to_dict
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.timezone import get_current_timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from app import config, formatters
from app.models import (
    CHILD_TYPES,
    DATE_PRECISIONS,
    NO_END_STATUSES,
    TV,
    Anime,
    BoardGame,
    Book,
    Comic,
    Episode,
    Game,
    Item,
    Manga,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)


def get_form_class(media_type):
    """Return the form class for the media type."""
    class_name = media_type.capitalize() + "Form"
    return globals().get(class_name, None)


def get_update_form(media, changes):
    """Return the form that validates and saves `changes` to a tracked media.

    `changes` maps form fields to their new values. The other fields keep the
    values of the media, so the form validates the updated media like the web
    form of an edit.
    """
    form_class = get_form_class(media.item.media_type)
    data = model_to_dict(media, fields=form_class._meta.fields)
    if issubclass(form_class, MediaForm):
        data.update(
            media_type=media.item.media_type,
            source=media.item.source,
            media_id=media.item.media_id,
        )
    data.update(changes)
    return form_class(data, instance=media)


class CustomDurationField(forms.CharField):
    """Custom form field for duration input that accepts multiple time formats."""

    def _parse_hours_minutes(self, value):
        """Parse hours and minutes from various time formats.

        Supported formats:
        - Plain number (hours only): "5"
        - Plain float number (hours and minutes): "1.5"
        - HH:MM: "5:30"
        - Nh Nmin: "5h 30min"
        - NhNmin: "5h30min"
        - Nmin: "30min"
        - Nh: "5h"
        """
        if value.isdigit() or "." in value:  # e.g. "5" or "3.5" for 3h 30min
            converted_to_float = float(value)
            if math.isfinite(converted_to_float) and converted_to_float >= 0:
                frac, hours = math.modf(converted_to_float)
                return int(hours), int(frac * 60)

        if ":" in value:  # hh:mm format
            hours, minutes = value.split(":")
            return int(hours), int(minutes)

        if " " in value:  # [n]h [n]min format
            hours, minutes = value.split(" ")
            return int(hours.strip("h")), int(minutes.strip("min"))

        if "h" in value and "min" in value:  # [n]h[n]min format
            hours, minutes = value.split("h")
            return int(hours), int(minutes.strip("min"))

        if "min" in value:  # [n]min format
            return 0, int(value.strip("min"))

        if "h" in value:  # [n]h format
            return int(value.strip("h")), 0

        msg = gettext("Invalid time format")
        raise ValueError(msg)

    def _validate_minutes(self, minutes):
        """Validate that minutes are within acceptable range."""
        max_min = 59
        if not (0 <= minutes <= max_min):
            msg = gettext("Minutes must be between 0 and %(max_min)s.") % {
                "max_min": max_min,
            }
            raise forms.ValidationError(msg)

    def clean(self, value):
        """Validate and convert the duration to total minutes.

        The web form submits strings, which are parsed as durations, with plain
        numbers as hours. Numbers come from code like the REST API, and they are
        already minutes.
        """
        if isinstance(value, int):
            return value

        cleaned_value = super().clean(value)
        if not cleaned_value:
            return 0

        try:
            hours, minutes = self._parse_hours_minutes(cleaned_value)
            self._validate_minutes(minutes)
            return hours * 60 + minutes
        except ValueError as e:
            msg = gettext(
                "Invalid time format. Provide duration in hours "
                "(e.g., '5', '1.5'), hours and minutes "
                "(e.g., '5:30', '5h 30min'), or just minutes "
                "(e.g., '30min')."
            )
            raise forms.ValidationError(msg) from e


class ManualItemForm(forms.ModelForm):
    """Form for adding items to the database."""

    parent_tv = forms.ModelChoiceField(
        required=False,
        queryset=TV.objects.none(),
        empty_label=_("Select"),
        label=_("Parent TV Show"),
    )

    parent_season = forms.ModelChoiceField(
        required=False,
        queryset=Season.objects.none(),
        empty_label=_("Select"),
        label=_("Parent Season"),
    )

    class Meta:
        """Bind form to model."""

        model = Item
        fields = [
            "media_type",
            "title",
            "image",
            "season_number",
            "episode_number",
        ]

    def __init__(self, *args, **kwargs):
        """Initialize the form."""
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        if self.user:
            self.fields["parent_tv"].queryset = TV.objects.filter(
                user=self.user,
                item__source=Sources.MANUAL.value,
                item__media_type=MediaTypes.TV.value,
            )
            self.fields["parent_season"].queryset = Season.objects.filter(
                user=self.user,
                item__source=Sources.MANUAL.value,
                item__media_type=MediaTypes.SEASON.value,
            )
        self.fields["image"].required = False
        self.fields["title"].required = False

    def clean(self):
        """Validate the form."""
        cleaned_data = super().clean()
        image = cleaned_data.get("image")
        media_type = cleaned_data.get("media_type")

        if not image:
            cleaned_data["image"] = settings.IMG_NONE

        # Title not required for season/episode
        if media_type in CHILD_TYPES:
            if media_type == MediaTypes.SEASON.value:
                parent = cleaned_data.get("parent_tv")
                if not parent:
                    self.add_error(
                        "parent_tv",
                        gettext("Parent TV show is required for seasons"),
                    )
                    return cleaned_data
                cleaned_data["title"] = parent.item.title
                cleaned_data["episode_number"] = None
            else:  # episode
                parent = cleaned_data.get("parent_season")
                if not parent:
                    self.add_error(
                        "parent_season",
                        gettext("Parent season is required for episodes"),
                    )
                    return cleaned_data
                cleaned_data["title"] = parent.item.title
                cleaned_data["season_number"] = parent.item.season_number
        else:
            # For standalone media, title is required
            if not cleaned_data.get("title"):
                self.add_error(
                    "title",
                    gettext("Title is required for this media type"),
                )
            cleaned_data["season_number"] = None
            cleaned_data["episode_number"] = None

        return cleaned_data

    def save(self, commit=True):  # noqa: FBT002
        """Save the form and handle manual media ID generation."""
        instance = super().save(commit=False)
        instance.source = Sources.MANUAL.value

        if instance.media_type == MediaTypes.SEASON.value:
            parent_tv = self.cleaned_data["parent_tv"]
            instance.media_id = parent_tv.item.media_id
        elif instance.media_type == MediaTypes.EPISODE.value:
            parent_season = self.cleaned_data["parent_season"]
            instance.media_id = parent_season.item.media_id
            instance.season_number = parent_season.item.season_number
        else:
            instance.media_id = Item.generate_manual_id()

        if commit:
            instance.save()
        return instance


def use_scale(form, scale):
    """Show and ask the score of a form on the user's rating scale."""
    if not formatters.converts(scale) or "score" not in form.fields:
        return
    stored = form.initial.get("score")
    if stored is not None:
        form.initial["score"] = formatters.display(stored, scale)
    widget = forms.TextInput(attrs={"placeholder": "- + ++"})
    if scale != formatters.THUMBS:
        top = formatters.top(scale)
        step = 1 if scale == formatters.HUNDRED else 0.5
        widget = forms.NumberInput(
            attrs={"min": 0, "max": top, "step": step, "placeholder": f"0-{top}"}
        )
    form.fields["score"].widget = widget
    form.score_scale = scale


def stored_score(data, stored=None):
    """Turn a score typed on a scale (named by score_scale) back into 0 to 10.

    An unchanged value keeps the stored number, so saving a form never rounds it.
    """
    scale, raw = data.get("score_scale"), data.get("score")
    if not raw or not formatters.converts(scale):
        return data
    data = data.copy()
    if stored is not None and raw == formatters.display(stored, scale):
        data["score"] = str(stored)
        return data
    try:
        data["score"] = str(formatters.to_stored(raw, scale).quantize(Decimal("0.1")))
    except (ValueError, InvalidOperation):
        data["score"] = "-1"  # rejected by the field, so the user sees an error
    return data


class MediaForm(forms.ModelForm):
    """Base form for all media types."""

    instance_id = forms.CharField(widget=forms.HiddenInput(), required=False)
    media_type = forms.CharField(widget=forms.HiddenInput(), required=True)
    source = forms.CharField(widget=forms.HiddenInput(), required=True)
    media_id = forms.CharField(widget=forms.HiddenInput(), required=True)

    def __init__(self, *args, user=None, **kwargs):
        """Offer only the statuses that make sense for this media type."""
        super().__init__(*args, **kwargs)
        media_type = getattr(getattr(self.instance, "item", None), "media_type", None)
        if media_type is None and self.data:
            media_type = self.data.get("media_type")
        if user is None and getattr(self.instance, "user_id", None):
            user = self.instance.user
        if "end_date" in self.fields:
            self._add_precision()
        if media_type and "status" in self.fields:
            choices = config.statuses_for(media_type, user)
            if self.is_bound:
                # a narrowed menu must not break imports or API writes
                defaults = config.statuses_for(media_type)
                choices = [*choices, *(c for c in defaults if c not in choices)]
            current = self.instance.status if self.instance.pk else None
            if current and current not in {value for value, _label in choices}:
                choices = [*choices, (current, dict(Status.choices)[current])]
            self.fields["status"].choices = choices

    def _add_precision(self):
        """Offer "about a year" and "date unknown" next to each date."""
        order = []
        for date, field, year_field, label, year_label in self._date_fields():
            self.fields[field] = forms.ChoiceField(
                required=False, label=label, choices=DATE_PRECISIONS
            )
            self.fields[year_field] = forms.IntegerField(
                required=False, min_value=1900, max_value=2100, label=year_label
            )
            precision = getattr(self.instance, field)
            self.initial[field] = precision
            if precision == "year" and (value := getattr(self.instance, date)):
                self.initial[year_field] = timezone.localtime(value).year
            order += [date, field, year_field]
        first = next(name for name in self.fields if name in order)
        names = list(self.fields)
        at = names.index(first)
        rest = [name for name in names if name not in order]
        self.order_fields([*rest[:at], *order, *rest[at:]])

    def _date_fields(self):
        """Return the date fields of this form with their precision fields."""
        rows = (
            (
                "start_date",
                "start_precision",
                "about_start_year",
                _("How exact is the start date"),
                _("About which start year"),
            ),
            (
                "end_date",
                "date_precision",
                "about_year",
                _("How exact is the end date"),
                _("About which end year"),
            ),
        )
        return [row for row in rows if row[0] in self.fields]

    def _clean_precision(self, data):
        """Turn "about 2023" and "date unknown" into stored values."""
        for date, field, year_field, *_labels in self._date_fields():
            value = data.get(date)
            year = data.get(year_field)
            source = field
            # one "unknown" from before the split covered both dates
            if (
                field == "start_precision"
                and self.add_prefix(field) not in self.data
                and self.data.get(self.add_prefix("date_precision")) == "unknown"
            ):
                source = "date_precision"
            if self.add_prefix(source) not in self.data and not year:
                if value != getattr(self.instance, date):
                    setattr(self.instance, field, "")
                continue
            precision = self.data.get(self.add_prefix(source)) or (
                "year" if year else ""
            )
            if precision == "unknown":
                data[date] = None
            elif precision == "year":
                year = year or (value and timezone.localtime(value).year)
                if not year:
                    self.add_error(year_field, gettext("Give the year."))
                    continue
                data[date] = datetime(year, 7, 1, 12, tzinfo=get_current_timezone())
            setattr(self.instance, field, precision)
        self._order_rough_dates(data)

    def _order_rough_dates(self, data):
        """Keep a rough date on the right side of an exact one of the same year."""
        start, end = data.get("start_date"), data.get("end_date")
        if not (start and end and start > end):
            return
        if timezone.localtime(start).year > timezone.localtime(end).year:
            return
        if self.instance.start_precision == "year":
            data["start_date"] = end
        elif self.instance.date_precision == "year":
            data["end_date"] = start

    class Meta:
        """Define fields and input types."""

        labels = {
            "score": _("Score"),
            "progress": _("Progress"),
            "status": _("Status"),
            "start_date": _("Start date"),
            "end_date": _("End date"),
            "notes": _("Notes"),
        }
        fields = [
            "score",
            "progress",
            "status",
            "start_date",
            "end_date",
            "notes",
        ]
        widgets = {
            "score": forms.NumberInput(
                attrs={"min": 0, "max": 10, "step": 0.1, "placeholder": "0-10"},
            ),
            "progress": forms.NumberInput(attrs={"min": 0}),
            "start_date": forms.DateTimeInput(
                attrs={"type": "datetime-local", "step": 1}
            )
            if settings.TRACK_TIME
            else forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateTimeInput(attrs={"type": "datetime-local", "step": 1})
            if settings.TRACK_TIME
            else forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(
                attrs={"placeholder": _("Add any notes or comments..."), "rows": "5"},
            ),
        }

    def clean(self):
        """Validate that the end date is not before the start date."""
        cleaned_data = super().clean()
        if "date_precision" in self.fields:
            self._clean_precision(cleaned_data)
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if cleaned_data.get("status") in NO_END_STATUSES:
            self.instance.date_precision = ""
            # Nothing has finished, so a leftover end date is dropped, not judged.
            cleaned_data["end_date"] = None
            return cleaned_data
        if start_date and end_date and start_date > end_date:
            self.add_error(
                "end_date",
                gettext("End date cannot be before start date."),
            )
        return cleaned_data


class MangaForm(MediaForm):
    """Form for manga."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Manga
        labels = {
            "progress": format_lazy(
                _("Progress ({unit})"),
                unit=config.get_translated_unit(MediaTypes.MANGA.value, plural=True),
            ),
        }


class AnimeForm(MediaForm):
    """Form for anime."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Anime
        fields = [*MediaForm.Meta.fields, "show_parts"]
        labels = {
            **MediaForm.Meta.labels,
            "show_parts": _("Show season or episode ratings"),
        }


class MovieForm(MediaForm):
    """Form for movies."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Movie
        fields = [
            "score",
            "status",
            "start_date",
            "end_date",
            "notes",
        ]


class GameForm(MediaForm):
    """Form for games."""

    progress = CustomDurationField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "hh:mm"}),
        label=_("Progress (Time Played)"),
    )

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Game


class BookForm(MediaForm):
    """Form for books."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Book
        labels = {
            "progress": format_lazy(
                _("Progress ({unit})"),
                unit=config.get_translated_unit(MediaTypes.BOOK.value, plural=True),
            ),
        }


class ComicForm(MediaForm):
    """Form for comics."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Comic
        labels = {
            "progress": format_lazy(
                _("Progress ({unit})"),
                unit=config.get_translated_unit(MediaTypes.COMIC.value, plural=True),
            ),
        }


class BoardgameForm(MediaForm):
    """Form for board games."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = BoardGame
        labels = {
            "progress": format_lazy(
                _("Progress ({unit})"),
                unit=config.get_translated_unit(
                    MediaTypes.BOARDGAME.value,
                    plural=True,
                ),
            ),
        }


class TvForm(MediaForm):
    """Form for TV shows."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = TV
        fields = ["score", "status", "notes", "show_parts"]
        labels = {**MediaForm.Meta.labels, "show_parts": _("Show season ratings")}


class SeasonForm(MediaForm):
    """Form for seasons."""

    season_number = forms.IntegerField(widget=forms.HiddenInput(), required=False)

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Season
        fields = [
            "score",
            "status",
            "notes",
            "show_parts",
        ]
        labels = {**MediaForm.Meta.labels, "show_parts": _("Show episode ratings")}


class EpisodeForm(forms.ModelForm):
    """Form for episodes."""

    class Meta:
        """Bind form to model."""

        model = Episode
        fields = ("end_date", "notes", "score")
        widgets = {
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        """Initialize the form."""
        super().__init__(*args, **kwargs)

        if settings.TRACK_TIME:
            self.fields["end_date"].widget = forms.DateTimeInput(
                attrs={"type": "datetime-local", "step": 1},
            )
        else:
            self.fields["end_date"].widget = forms.DateInput(
                attrs={"type": "date"},
            )
