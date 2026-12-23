"""Start tracking media, from their providers or created manually.

Used by the web views and by the REST API. The functions raise the errors
below instead of answering a request, so each caller words them its own way.
"""

import logging

from django.apps import apps
from django.db import IntegrityError, transaction

from app.forms import ManualItemForm, get_form_class
from app.models import Item, MediaTypes, Season, Status
from app.providers import services

logger = logging.getLogger(__name__)


class TrackingError(Exception):
    """Raised when a media can't be tracked."""


class InvalidFormError(TrackingError):
    """Raised when the submitted fields don't validate."""

    def __init__(self, form):
        """Keep the form, whose errors say what is wrong."""
        super().__init__(form.errors.as_json())
        self.form = form


class AlreadyTrackedError(TrackingError):
    """Raised when the user already tracks a media that can only be tracked once."""

    def __init__(self, item):
        """Keep the item of the media."""
        super().__init__(f"{item} is already tracked.")
        self.item = item


class DuplicateItemError(TrackingError):
    """Raised when a manual item with the same title and numbers exists."""

    def __init__(self, item):
        """Keep the unsaved item, with the title and numbers that were submitted."""
        super().__init__(f"{item} already exists.")
        self.item = item


def get_or_create_item(media_type, media_id, source, season_number=None):
    """Return the item of a media from a provider, created if it doesn't exist.

    The metadata is fetched even if the item exists, so a ProviderAPIError is
    raised if the provider doesn't have the media.
    """
    metadata = services.get_media_metadata(
        media_type,
        media_id,
        source,
        [season_number],
    )
    item, _created = Item.objects.get_or_create(
        media_id=media_id,
        source=source,
        media_type=media_type,
        season_number=season_number,
        defaults={
            "title": metadata["title"],
            "image": metadata["image"],
        },
    )
    return item


def track_media(user, media_type, media_id, source, data, season_number=None):
    """Track a media from a provider for the user, and return it.

    `data` holds the fields of the media form, such as the status and score.
    """
    item = get_or_create_item(media_type, media_id, source, season_number)
    return _save_media(item, data, user=user)


def track_manual_media(user, data):
    """Create a manual item from `data` and track it for the user, and return it.

    `data` holds the fields of the manual item form and of the media form.
    Seasons and episodes are added to the parent TV show or season they name.
    """
    item_form = ManualItemForm(data, user=user)
    if not item_form.is_valid():
        raise InvalidFormError(item_form)

    # Episodes belong to the user through their season
    media_type = item_form.cleaned_data["media_type"]
    if media_type == MediaTypes.EPISODE.value:
        owner = {"related_season": item_form.cleaned_data["parent_season"]}
    elif media_type == MediaTypes.SEASON.value:
        owner = {"user": user, "related_tv": item_form.cleaned_data["parent_tv"]}
    else:
        owner = {"user": user}

    # The item is rolled back if the media fields don't validate
    with transaction.atomic():
        try:
            item = item_form.save()
        except IntegrityError:
            raise DuplicateItemError(item_form.instance) from None
        return _save_media(item, data, **owner)


def note_today(instance, data):
    """Record what the form answered to "did you do it today?".

    Forms that ask send ask_today. API clients and imports do not, and keep the
    user's quick watch date preference.
    """
    if data.get("ask_today"):
        instance.watched_today = bool(data.get("watched_today"))


def _save_media(item, data, **owner):
    """Validate the media form for a new media of `item`, and save it.

    `owner` holds the user, and the parent of a season or an episode.
    """
    form_data = data.copy()
    form_data["media_type"] = item.media_type
    form_data["source"] = item.source
    form_data["media_id"] = item.media_id

    model = apps.get_model(app_label="app", model_name=item.media_type)
    form = get_form_class(item.media_type)(
        form_data,
        instance=model(item=item, **owner),
    )
    if not form.is_valid():
        raise InvalidFormError(form)

    note_today(form.instance, data)
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        raise AlreadyTrackedError(item) from None

    logger.info("%s saved successfully.", form.instance)
    return form.instance


def watch_episode(  # noqa: PLR0913
    user,
    media_id,
    source,
    season_number,
    episode_number,
    *,
    end_date=None,
    notes="",
    score=None,
):
    """Add a watch of an episode of a TV show season, and return the episode.

    If the user doesn't track the season yet, it's tracked as in progress.
    """
    try:
        season = Season.objects.get(
            item__media_id=media_id,
            item__source=source,
            item__season_number=season_number,
            item__episode_number=None,
            user=user,
        )
    except Season.DoesNotExist:
        tv_with_seasons_metadata = services.get_media_metadata(
            "tv_with_seasons",
            media_id,
            source,
            [season_number],
        )
        season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]

        item, _created = Item.objects.get_or_create(
            media_id=media_id,
            source=source,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
            defaults={
                "title": tv_with_seasons_metadata["title"],
                "image": season_metadata["image"],
            },
        )
        season = Season.objects.create(
            item=item,
            user=user,
            score=None,
            status=Status.IN_PROGRESS.value,
            notes="",
        )
        logger.info("%s did not exist, it was created successfully.", season)

    return season.watch(episode_number, end_date, notes, score)
