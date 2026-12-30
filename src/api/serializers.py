import contextlib
from datetime import UTC

from django.conf import settings
from django.db import models
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    extend_schema_field,
    extend_schema_serializer,
)
from rest_framework import serializers

from app.helpers import apply_custom_image
from app.models import (
    TV,
    Anime,
    BasicMedia,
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
from app.providers import tmdb
from events.models import Event
from lists.models import CustomList, CustomListItem
from users.models import (
    WATCH_PROVIDER_REGION_UNSET,
    MediaStatusChoices,
    User,
    WeekStartDayChoices,
)

from .changes_history_processor import (
    get_changes_from_diff,
    get_changes_from_new_record,
)
from .helpers import (
    LIST_SORTS,
    MEDIA_STATUS_CHOICES,
    MEDIA_TYPE_COMPLETE_VALID_LIST,
    MEDIA_TYPE_VALID_LIST,
    SOURCES_COMPLETE_VALID_LIST,
    SOURCES_VALID_LIST,
    build_item_id,
    build_parent_id,
    get_media_status,
)


class ItemIdField(serializers.CharField):
    """Custom field to generate item_id string."""

    def to_representation(self, item):  # noqa: D102
        return build_item_id(item)


class ParentIdField(serializers.CharField):
    """Custom field to generate parent_id string for seasons and episodes."""

    def __init__(self, **kwargs):
        """Initialize the field, it's null for medias without a parent."""
        kwargs.setdefault("allow_null", True)
        super().__init__(**kwargs)

    def to_representation(self, item):  # noqa: D102
        return build_parent_id(item)


class UTCDateTimeField(serializers.DateTimeField):
    """DateTimeField that returns the datetimes in UTC."""

    def __init__(self, **kwargs):
        """Initialize the field with the UTC timezone."""
        kwargs.setdefault("default_timezone", UTC)
        super().__init__(**kwargs)

    def to_internal_value(self, value):
        """Parse datetimes in the server timezone, then normalize to UTC."""
        field_timezone = getattr(self, "timezone", None)
        has_field_timezone = hasattr(self, "timezone")
        self.timezone = timezone.get_current_timezone()
        try:
            value = super().to_internal_value(value)
        finally:
            if has_field_timezone:
                self.timezone = field_timezone
            else:
                del self.timezone
        return value.astimezone(field_timezone) if field_timezone is not None else value


class UTCModelSerializer(serializers.ModelSerializer):
    """ModelSerializer that returns the datetime model fields in UTC."""

    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        models.DateTimeField: UTCDateTimeField,
    }


class MediaStatusChoiceField(serializers.ChoiceField):
    """Custom field for media status options."""

    def __init__(self, **kwargs):
        """Initialize with predefined status choices."""
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        status_choices = MEDIA_STATUS_CHOICES
        kwargs["choices"] = status_choices
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        """Convert the API integer status to the model status."""
        value = super().to_internal_value(data)
        return get_media_status(value, reverse=True)

    def to_representation(self, value):
        """Convert the model status to the API integer status."""
        return get_media_status(value)


class MediaSourceChoiceField(serializers.ChoiceField):
    """Custom field for media source options."""

    def __init__(self, **kwargs):
        """Initialize with predefined source choices."""
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        kwargs["choices"] = SOURCES_VALID_LIST
        super().__init__(**kwargs)


class MediaSourceCompleteChoiceField(serializers.ChoiceField):
    """Custom field for media source options including manual."""

    def __init__(self, **kwargs):
        """Initialize with predefined source choices including manual."""
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        kwargs["choices"] = SOURCES_COMPLETE_VALID_LIST
        super().__init__(**kwargs)


class MediaTypeChoiceField(serializers.ChoiceField):
    """Custom field for media type options."""

    def __init__(self, **kwargs):
        """Initialize with predefined media type choices."""
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        kwargs["choices"] = MEDIA_TYPE_VALID_LIST
        super().__init__(**kwargs)


class MediaTypeCompleteChoiceField(serializers.ChoiceField):
    """Custom field for complete media type options."""

    def __init__(self, **kwargs):
        """Initialize with predefined complete media type choices."""
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        kwargs["choices"] = MEDIA_TYPE_COMPLETE_VALID_LIST
        super().__init__(**kwargs)


class ItemSerializer(serializers.ModelSerializer):
    """Serializer used for item details."""

    media_id = serializers.SerializerMethodField()

    @extend_schema_field(str)
    def get_media_id(self, obj):
        """Return media_id preserving alphanumeric provider IDs."""
        media_id = getattr(obj, "media_id", None)
        if media_id is None:
            return None
        return str(media_id)

    class Meta:  # noqa: D106
        model = Item
        # The custom cover is already the item image
        exclude = ("id", "custom_image")


class ChangesHistoryChangeSerializer(serializers.Serializer):
    """Serializer for a single change in a history entry."""

    field = serializers.ChoiceField(
        choices=["end_date", "notes", "progress", "score", "start_date", "status"]
    )
    old_value = serializers.JSONField(allow_null=True, required=False)
    new_value = serializers.JSONField(allow_null=True, required=False)


class ChangesHistoryEntrySerializer(serializers.Serializer):
    """Serializer that builds a change-based history entry."""

    id = serializers.IntegerField(source="history_id", allow_null=True, required=False)
    item_id = ItemIdField(source="item_obj", allow_null=True, required=False)
    timestamp = UTCDateTimeField(source="history_date", allow_null=True, required=False)
    changes = serializers.SerializerMethodField()

    @extend_schema_field(ChangesHistoryChangeSerializer(many=True))
    def get_changes(self, obj):
        """Return the changes from the previous record of the history entry."""
        media_type = self.context.get("media_type")
        prev = getattr(obj, "prev_record", None)
        if prev is not None:
            changes = get_changes_from_diff(obj, prev, media_type)
        else:
            changes = get_changes_from_new_record(obj, media_type)

        status_field = MediaStatusChoiceField()
        for change in changes:
            if change.get("field") == "status":
                change["old_value"] = status_field.to_representation(
                    change.get("old_value"),
                )
                change["new_value"] = status_field.to_representation(
                    change.get("new_value"),
                )
        return ChangesHistoryChangeSerializer(changes, many=True).data


class ApiMessageResponseSerializer(serializers.Serializer):
    """Standard API message response serializer."""

    detail = serializers.CharField()


class ApiErrorResponseSerializer(serializers.Serializer):
    """Standard API error response serializer."""

    detail = serializers.CharField()
    errors = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()),
        required=False,
        help_text="Validation errors, keyed by field name.",
    )
    debug = serializers.CharField(
        required=False,
        help_text="Exception message, only returned when DEBUG is enabled.",
    )


@extend_schema_serializer(
    examples=[
        OpenApiExample(
            "Basic list creation",
            description="Basic list creation example.",
            summary="Basic list creation example",
            value={"name": "Favourites"},
        ),
        OpenApiExample(
            "Complete list creation",
            description="Complete list creation example.",
            summary="Complete list creation example",
            value={
                "name": "Favourites",
                "description": "My favourite items.",
                "collaborators": [1, 2, 3],
            },
        ),
    ]
)
class ListCreateRequestSerializer(serializers.Serializer):
    """Request serializer for custom list creation."""

    name = serializers.CharField()
    description = serializers.CharField(required=False, allow_blank=True)
    collaborators = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        help_text="List of username ids allowed to collaborate on this list.",
    )


class ListUpdateRequestSerializer(serializers.Serializer):
    """Request serializer for partial custom list updates."""

    name = serializers.CharField(required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    collaborators = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        help_text="List of username ids allowed to collaborate on this list.",
    )


class PaginationSerializer(serializers.Serializer):
    """Common pagination metadata serializer."""

    total = serializers.IntegerField()
    limit = serializers.IntegerField()
    offset = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)


class PaginatedChangesHistoryResponseSerializer(serializers.Serializer):
    """Paginated changes history serializer."""

    pagination = PaginationSerializer()
    results = ChangesHistoryEntrySerializer(many=True)


class StatisticsMediaCountSerializer(serializers.Serializer):
    """Serializer for media count by enabled types in statistics response."""

    total = serializers.IntegerField()
    tv = serializers.IntegerField(required=False)
    season = serializers.IntegerField(required=False)
    movie = serializers.IntegerField(required=False)
    anime = serializers.IntegerField(required=False)
    manga = serializers.IntegerField(required=False)
    game = serializers.IntegerField(required=False)
    book = serializers.IntegerField(required=False)
    comic = serializers.IntegerField(required=False)
    boardgame = serializers.IntegerField(required=False)


class ListMinimizedSerializer(serializers.Serializer):
    """Serializer for minimized list information."""

    list_id = serializers.IntegerField()
    list_item_id = serializers.IntegerField(allow_null=True)


class EventSerializer(UTCModelSerializer):
    """Serializer used for calendar events."""

    item = serializers.SerializerMethodField()
    item_id = serializers.SerializerMethodField()
    parent_id = serializers.SerializerMethodField()

    class Meta:  # noqa: D106
        model = Event
        fields = "__all__"

    def _released_item(self, event):
        """Return the released item, the episode for the events with a number."""
        item = event.item
        if event.content_number is None:
            return item
        return Item(
            media_id=item.media_id,
            source=item.source,
            media_type=MediaTypes.EPISODE.value
            if item.media_type == MediaTypes.SEASON.value
            else item.media_type,
            title=item.title,
            image=item.image,
            season_number=item.season_number,
            episode_number=event.content_number,
        )

    @extend_schema_field(ItemSerializer)
    def get_item(self, obj):
        """Return the released item."""
        return ItemSerializer(self._released_item(obj)).data

    def get_item_id(self, obj) -> str:
        """Return the item_id of the released item."""
        return build_item_id(self._released_item(obj))

    def get_parent_id(self, obj) -> str | None:
        """Return the parent_id of the released item."""
        return build_parent_id(self._released_item(obj))


class PaginatedEventsSerializer(serializers.Serializer):
    """Serializer for paginated calendar events."""

    pagination = PaginationSerializer()
    results = EventSerializer(many=True)


class HealthCheckSerializer(serializers.Serializer):
    """Serializer for individual health checks."""

    status = serializers.SerializerMethodField()
    error = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ChoiceField(choices=["ok", "error"]))
    def get_status(self, result):
        """Return the status of the health check result."""
        return "error" if result.error else "ok"

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_error(self, result):
        """Return the error of the health check, detailed only in debug mode."""
        if not result.error:
            return None
        return str(result.error) if settings.DEBUG else "Check failed"


class HealthResponseSerializer(serializers.Serializer):
    """Serializer for health check response."""

    status = serializers.SerializerMethodField()
    timestamp = UTCDateTimeField()
    checks = serializers.DictField(child=HealthCheckSerializer())

    @extend_schema_field(serializers.ChoiceField(choices=["ok", "unavailable"]))
    def get_status(self, health):
        """Return the overall status, unavailable if any check failed."""
        if any(result.error for result in health["checks"].values()):
            return "unavailable"
        return "ok"


class EpisodeHistory:
    """History entry of the watch of an episode."""

    score = None
    progress = 1
    status = Status.COMPLETED.value

    def __init__(self, episode):
        """Wrap the watched episode."""
        self.id = episode.id
        self.created_at = episode.created_at
        self.end_date = episode.end_date
        self.progressed_at = self.end_date
        self.start_date = None
        self.notes = episode.notes


class HistorySerializer(serializers.Serializer):
    """Serializer for watch history entries."""

    consumption_id = serializers.IntegerField(
        source="id",
        help_text=(
            "The id of the media consumption (id numbers are global for all "
            "consumptions of all medias of the same type, they aren't "
            "sequential per media)."
        ),
    )
    created = UTCDateTimeField(source="created_at", allow_null=True)
    score = serializers.FloatField(allow_null=True)
    progress = serializers.IntegerField(allow_null=True)
    progressed_at = UTCDateTimeField(allow_null=True)
    status = MediaStatusChoiceField()
    start_date = UTCDateTimeField(allow_null=True)
    end_date = UTCDateTimeField(allow_null=True)
    notes = serializers.CharField(allow_null=True)

    def to_representation(self, instance):
        """Serialize a media consumption, or the single watch of an episode."""
        if isinstance(instance, Episode):
            instance = EpisodeHistory(instance)
        return super().to_representation(instance)


class PaginatedHistoryResponseSerializer(serializers.Serializer):
    """Serializer for paginated watch history."""

    pagination = PaginationSerializer()
    results = HistorySerializer(many=True)


class InfoSerializer(serializers.Serializer):
    """Serializer for the info endpoint."""

    version = serializers.CharField(source="VERSION")
    debug = serializers.BooleanField(source="DEBUG")
    frontend_url = serializers.SerializerMethodField()
    language = serializers.CharField(source="LANGUAGE_CODE")
    timezone = serializers.CharField(source="TIME_ZONE")
    admin_enabled = serializers.BooleanField(source="ADMIN_ENABLED")
    track_time = serializers.BooleanField(source="TRACK_TIME")

    @extend_schema_field(serializers.URLField())
    def get_frontend_url(self, obj):
        """Return the base URL of the app, or the local one if it isn't set."""
        return obj.BASE_URL or "http://localhost:8000"


class PaginatedListsMinimizedResponseSerializer(serializers.Serializer):
    """Paginated response serializer for minimized list information."""

    pagination = PaginationSerializer()
    results = ListMinimizedSerializer(many=True)


class UserSerializer(serializers.Serializer):
    """Serializer for user information."""

    id = serializers.IntegerField()
    username = serializers.CharField()


class PublicProfileSerializer(serializers.Serializer):
    """Serializer for the public information of a user."""

    username = serializers.CharField()
    enabled_media_types = serializers.ListField(
        child=MediaTypeCompleteChoiceField(),
        source="get_enabled_media_types",
    )


# Media types with their own preferences
PREFERENCE_MEDIA_TYPES = [
    media_type
    for media_type in MediaTypes.values
    if media_type != MediaTypes.EPISODE.value
]

# Preferences that also change what the API returns
GENERAL_PREFERENCE_FIELDS = (
    *(f"{media_type}_enabled" for media_type in PREFERENCE_MEDIA_TYPES),
    "include_specials",
    "language",
    "show_adult_titles",
    "week_start_day",
    "watch_provider_region",
)

# Preferences that only change the web UI
WEBUI_PREFERENCE_FIELDS = (
    "home_sort",
    "home_hide_unreleased",
    *(
        f"{media_type}_{suffix}"
        for media_type in PREFERENCE_MEDIA_TYPES
        for suffix in ("layout", "sort", "status")
    ),
    "clickable_media_cards",
    "obfuscate_unseen_episodes",
    "quick_watch_date",
    "date_format",
    "time_format",
    "progress_bar",
    "hide_completed_recommendations",
    "hide_zero_rating",
    "calendar_layout",
    "lists_sort",
    "list_detail_sort",
    "list_detail_status",
)


class PreferenceStatusField(MediaStatusChoiceField):
    """Status filter preference: an API status, or null for all the statuses."""

    def __init__(self, **kwargs):
        """Accept null for all the statuses."""
        kwargs.setdefault("help_text", "Status filter, null to show all the statuses.")
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        """Convert null to the model value for all the statuses."""
        if data is None:
            return MediaStatusChoices.ALL
        return super().to_internal_value(data)

    def to_representation(self, value):
        """Return null for all the statuses."""
        if value == MediaStatusChoices.ALL:
            return None
        return super().to_representation(value)

    def validate_empty_values(self, data):
        """Pass null to `to_internal_value` instead of keeping it."""
        if data is None:
            return (False, data)
        return super().validate_empty_values(data)


class ListsSortField(serializers.ChoiceField):
    """Sort of the lists page, with the names of the lists endpoint sorts."""

    def __init__(self, **kwargs):
        """Initialize with the API sort names."""
        kwargs["choices"] = list(LIST_SORTS)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        """Convert the API sort name to the model value."""
        return LIST_SORTS[super().to_internal_value(data)]

    def to_representation(self, value):
        """Convert the model value to the API sort name."""
        return next(name for name, sort in LIST_SORTS.items() if sort == value)


class PreferencesSerializer(serializers.ModelSerializer):
    """Serializer for the preferences that also change what the API returns."""

    language = serializers.ChoiceField(
        choices=settings.LANGUAGES,
        help_text="Language of the web UI, the notifications and the import results.",
    )
    show_adult_titles = serializers.BooleanField(
        help_text="Show adult titles in the search results.",
    )
    week_start_day = serializers.ChoiceField(
        choices=WeekStartDayChoices.choices,
        help_text="First day of the week of the calendar and the activity statistics.",
    )
    watch_provider_region = serializers.CharField(
        max_length=5,
        allow_blank=True,
        help_text=(
            "TMDB region of the watch providers, an empty string to disable them, "
            f"or `{WATCH_PROVIDER_REGION_UNSET}` if it was never set."
        ),
    )

    class Meta:  # noqa: D106
        model = User
        fields = GENERAL_PREFERENCE_FIELDS

    def validate_watch_provider_region(self, value):
        """Check that the region is one of the TMDB watch provider regions."""
        if value in ("", WATCH_PROVIDER_REGION_UNSET):
            return value
        if value not in {region for region, _name in tmdb.watch_provider_regions()}:
            msg = "Invalid watch provider region."
            raise serializers.ValidationError(msg)
        return value


class WebUIPreferencesSerializer(serializers.ModelSerializer):
    """Serializer for the preferences that only affect the web UI."""

    lists_sort = ListsSortField(help_text="Sort of the lists page.")
    list_detail_status = PreferenceStatusField()

    class Meta:  # noqa: D106
        model = User
        fields = WEBUI_PREFERENCE_FIELDS

    def get_fields(self):
        """Use the API status values for the status filters of the media lists."""
        fields = super().get_fields()
        for media_type in PREFERENCE_MEDIA_TYPES:
            fields[f"{media_type}_status"] = PreferenceStatusField()
        return fields


class AccountSerializer(serializers.ModelSerializer):
    """Serializer for the account of the authenticated user."""

    class Meta:  # noqa: D106
        model = User
        fields = ("id", "username", "profile_private", "is_demo")
        read_only_fields = fields
        extra_kwargs = {
            "profile_private": {
                "help_text": "Whether the media lists are hidden from other users.",
            },
            "is_demo": {
                "help_text": "Demo accounts can't change their account or settings.",
            },
        }


class AccountUpdateSerializer(serializers.Serializer):
    """Serializer for updating the account fields."""

    username = serializers.CharField(required=False)
    profile_private = serializers.BooleanField(
        required=False,
        help_text="Whether the media lists are hidden from other users.",
    )


class PasswordChangeSerializer(serializers.Serializer):
    """Serializer for a password change."""

    old_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)


class TokenSerializer(serializers.Serializer):
    """Serializer for the API token of the authenticated user."""

    token = serializers.CharField()


class SearchCacheSerializer(serializers.Serializer):
    """Serializer for the result of clearing the search cache."""

    deleted = serializers.IntegerField(help_text="Number of cached searches deleted.")


class UntrackedMedia:
    """Media-like wrapper of an Item that the user doesn't track."""

    id = None
    created_at = None
    score = None
    status = None
    progress = None
    progressed_at = None
    start_date = None
    end_date = None
    notes = None

    def __init__(self, item):
        """Wrap the untracked item."""
        self.item = item


class MediaSerializer(serializers.Serializer):
    """Serializer used for media items."""

    id = serializers.IntegerField(source="item.id", allow_null=True, required=False)
    consumption_id = serializers.IntegerField(
        source="id", allow_null=True, required=False
    )
    item = ItemSerializer()
    item_id = ItemIdField(source="item", allow_null=True, required=False)
    parent_id = ParentIdField(source="item", allow_null=True, required=False)
    tracked = serializers.SerializerMethodField()
    created_at = UTCDateTimeField(allow_null=True, required=False)
    score = serializers.FloatField(allow_null=True)
    status = MediaStatusChoiceField()
    progress = serializers.IntegerField(allow_null=True)
    progressed_at = UTCDateTimeField(allow_null=True)
    start_date = UTCDateTimeField(allow_null=True)
    end_date = UTCDateTimeField(allow_null=True)
    notes = serializers.CharField(allow_null=True)
    lists = serializers.SerializerMethodField()

    def to_representation(self, instance):
        """Serialize the media, without its notes if the context hides them."""
        data = super().to_representation(instance)
        if self.context.get("hide_notes"):
            data["notes"] = None
        return data

    def get_tracked(self, obj) -> bool:
        """Return whether the user tracks the media."""
        return obj.id is not None

    @extend_schema_field(ListMinimizedSerializer(many=True))
    def get_lists(self, obj):
        """Return the lists of the media, from the instance or the context."""
        if hasattr(obj, "lists"):
            return obj.lists
        if obj.item is None:
            return []
        lists_by_item_id = self.context.get("lists_by_item_id", {})
        return lists_by_item_id.get(obj.item.id, [])


class EpisodeMedia:
    """Media-like wrapper of an episode, tracked or only in the provider metadata."""

    score = None
    notes = None

    def __init__(self, item, episode=None):
        """Wrap the episode item and its tracked episode, if any."""
        self.item = item
        self.id = getattr(episode, "id", None)
        self.created_at = getattr(episode, "created_at", None)
        self.start_date = None
        self.end_date = getattr(episode, "end_date", None)
        self.progressed_at = self.end_date
        self.notes = getattr(episode, "notes", None)
        tracked = episode is not None
        self.status = Status.COMPLETED.value if tracked else None
        self.progress = 1 if tracked else None


class EpisodeSerializer(MediaSerializer):
    """Serializer used for tracked episodes and episodes from the provider metadata."""

    def to_representation(self, instance):
        """Serialize an Episode or an episode of the provider metadata."""
        if isinstance(instance, Episode):
            return super().to_representation(EpisodeMedia(instance.item, instance))

        data = super().to_representation(self._provider_episode_media(instance))
        # Tracked episodes are saved with the show title, use the episode name
        # like untracked episodes and the episode detail endpoint
        if data.get("item") is not None and instance.get("name"):
            data["item"]["title"] = instance["name"]
        return data

    def _provider_episode_media(self, metadata):
        """Return the media of an episode from the provider metadata."""
        episode_number = metadata.get("episode_number")
        episode = self.context.get("tracked_episodes", {}).get(episode_number)

        if hasattr(episode, "item"):
            item = episode.item
        else:
            still_path = metadata.get("still_path")
            item = Item(
                media_id=metadata.get("show_id"),
                source=self.context.get("source"),
                media_type=MediaTypes.EPISODE.value,
                title=metadata.get("name") or "",
                image="https://image.tmdb.org/t/p/original" + still_path
                if still_path
                else settings.IMG_NONE,
                season_number=metadata.get("season_number"),
                episode_number=episode_number,
            )

        media = EpisodeMedia(item, episode)
        if hasattr(episode, "lists"):
            media.lists = episode.lists
        else:
            lists_by_number = self.context.get("lists_by_number", {})
            lists_by_item_id = self.context.get("lists_by_item_id", {})
            media.lists = lists_by_number.get(
                episode_number, []
            ) or lists_by_item_id.get(item.id, [])
        return media


class PaginatedEpisodesSerializer(serializers.Serializer):
    """Serializer for paginated episodes."""

    pagination = PaginationSerializer()
    results = EpisodeSerializer(many=True)


class EpisodeDetailsSerializer(serializers.Serializer):
    """Schema serializer for episode details."""

    air_date = serializers.DateField(required=False, allow_null=True)
    episode_number = serializers.IntegerField(required=False, allow_null=True)
    season_number = serializers.IntegerField(required=False, allow_null=True)
    runtime = serializers.IntegerField(required=False, allow_null=True)
    episode_type = serializers.CharField(required=False, allow_null=True)
    crew = serializers.ListField(child=serializers.DictField(), default=list)
    guest_stars = serializers.ListField(child=serializers.DictField(), default=list)


class CompleteEpisodeSerializer(serializers.Serializer):
    """Serializer that builds a CompleteEpisode response."""

    id = serializers.IntegerField(
        allow_null=True,
        help_text=(
            "The id of the item in the database (not to be confused with the item_id, "
            "which is media provider specific), null if the item is not saved"
        ),
    )
    media_id = serializers.CharField()
    source = MediaSourceCompleteChoiceField()
    source_url = serializers.URLField(allow_null=True)
    media_type = MediaTypeCompleteChoiceField()
    title = serializers.CharField()
    max_progress = serializers.IntegerField()
    image = serializers.URLField(allow_null=True)
    synopsis = serializers.CharField(allow_null=True)
    genres = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=True,
        allow_null=True,
    )
    score = serializers.FloatField(allow_null=True)
    score_count = serializers.IntegerField(allow_null=True)
    details = EpisodeDetailsSerializer()
    related = serializers.DictField()
    item_id = ItemIdField()
    parent_id = ParentIdField()
    tracked = serializers.BooleanField()
    consumptions_number = serializers.IntegerField()
    consumptions = HistorySerializer(many=True)
    lists = ListMinimizedSerializer(many=True)

    def to_representation(self, instance):
        """Serialize the episode metadata with the user consumptions and lists."""
        media_metadata = instance.get("media_metadata", {})
        episode = instance.get("episode", {})
        user_medias = instance.get("user_medias", [])
        episode_number = episode.get("episode_number")

        episode_item = Item(
            media_id=media_metadata.get("media_id"),
            source=media_metadata.get("source"),
            media_type=MediaTypes.EPISODE.value,
            season_number=media_metadata.get("season_number"),
            episode_number=episode_number,
        )

        season_source_url = media_metadata.get("source_url")
        source_url = ""
        if season_source_url:
            source_url = f"{season_source_url}/episode/{episode_number}"

        image = (
            "https://image.tmdb.org/t/p/original" + episode.get("still_path")
            if episode.get("still_path")
            else None
        )

        return super().to_representation(
            {
                "id": user_medias[0].item_id if user_medias else None,
                "media_id": media_metadata.get("media_id"),
                "source": media_metadata.get("source"),
                "source_url": source_url,
                "media_type": MediaTypes.EPISODE.value,
                "title": episode.get("name"),
                "max_progress": 1,
                "image": image,
                "synopsis": episode.get("overview"),
                "genres": media_metadata.get("genres", []),
                "score": episode.get("vote_average"),
                "score_count": episode.get("vote_count"),
                "details": episode,
                "related": {},
                "item_id": episode_item,
                "parent_id": episode_item,
                "tracked": bool(user_medias),
                "consumptions_number": len(user_medias),
                "consumptions": user_medias,
                "lists": instance.get("lists", []),
            },
        )


class TimeToBeatSerializer(serializers.Serializer):
    """Serializer for the time to beat a game, in seconds."""

    hastily = serializers.IntegerField(required=False, allow_null=True)
    normally = serializers.IntegerField(required=False, allow_null=True)
    completely = serializers.IntegerField(required=False, allow_null=True)


class CompleteMediaSerializer(serializers.Serializer):
    """Serializer that builds a CompleteMedia response."""

    id = serializers.IntegerField(
        allow_null=True,
        help_text=(
            "The id of the item in the database (not to be confused with the item_id, "
            "which is media provider specific), null if the item is not saved"
        ),
    )
    media_id = serializers.CharField()
    source = MediaSourceCompleteChoiceField()
    source_url = serializers.URLField(allow_null=True)
    media_type = MediaTypeCompleteChoiceField()
    title = serializers.CharField()
    max_progress = serializers.IntegerField(
        allow_null=True,
        help_text=(
            "Total episodes, chapters, pages, issues... null when the provider "
            "doesn't know it. Movies are always 1."
        ),
    )
    image = serializers.URLField(allow_null=True)
    synopsis = serializers.CharField(allow_null=True)
    genres = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=True,
        allow_null=True,
    )
    score = serializers.FloatField(allow_null=True)
    score_count = serializers.IntegerField(allow_null=True)
    details = serializers.SerializerMethodField()
    related = serializers.SerializerMethodField()
    external_links = serializers.DictField(
        child=serializers.URLField(),
        help_text=(
            "Links to other sites (e.g. IMDb, TVDB, Wikidata, Letterboxd), "
            "only for movies, tv series and seasons."
        ),
    )
    time_to_beat = TimeToBeatSerializer(
        allow_null=True,
        help_text="Time to beat the game in seconds, only for games.",
    )
    item_id = ItemIdField()
    parent_id = ParentIdField()
    tracked = serializers.BooleanField()
    consumptions_number = serializers.IntegerField()
    consumptions = HistorySerializer(many=True)
    lists = ListMinimizedSerializer(many=True)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_details(self, obj):
        """Return the raw provider details payload."""
        if isinstance(obj, dict):
            return obj.get("details", {})
        return getattr(obj, "details", {})

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_related(self, obj):
        """Return the raw provider related payload."""
        if isinstance(obj, dict):
            return obj.get("related", {})
        return getattr(obj, "related", {})

    def _process_seasons(self, media_metadata, seasons_by_number=None):
        """Process seasons in related data."""
        if "related" not in media_metadata or media_metadata["related"] is None:
            media_metadata["related"] = {}
        if (
            "seasons" not in media_metadata["related"]
            or media_metadata["related"]["seasons"] is None
        ):
            media_metadata["related"]["seasons"] = []

        processed_seasons = []
        for season in media_metadata["related"]["seasons"]:
            season_number = season.get("season_number")
            tracked_season = (
                seasons_by_number.get(season_number) if seasons_by_number else None
            )

            if tracked_season is None:
                tracked_season = UntrackedMedia(
                    Item(
                        media_id=str(
                            season.get("media_id")
                            or media_metadata.get("media_id")
                            or "",
                        ),
                        source=season.get("source") or media_metadata.get("source"),
                        media_type=MediaTypes.SEASON.value,
                        title=season.get("season_title") or season.get("title") or "",
                        image=season.get("image") or settings.IMG_NONE,
                        season_number=season_number,
                    ),
                )

            processed_seasons.append(MediaSerializer(tracked_season).data)

        media_metadata["related"]["seasons"] = processed_seasons

    def _process_episodes(self, media_metadata, episodes_by_number=None):
        """Process episodes in media data."""
        if "related" not in media_metadata or media_metadata["related"] is None:
            media_metadata["related"] = {}
        if (
            "episodes" not in media_metadata["related"]
            or media_metadata["related"]["episodes"] is None
        ):
            media_metadata["related"]["episodes"] = []

        episodes = media_metadata.pop("episodes", [])
        serializer = EpisodeSerializer(
            context={
                "source": media_metadata.get("source"),
                "tracked_episodes": episodes_by_number or {},
            },
        )
        processed_episodes = [
            serializer.to_representation(episode) for episode in episodes
        ]

        media_metadata["related"]["episodes"] = processed_episodes

    def _apply_custom_cover(self, media_metadata):
        """Replace the image with the custom cover chosen for the media, if any."""
        # Episodes have no cover to customize
        if (
            media_metadata.get("media_id") is None
            or media_metadata.get("media_type") == MediaTypes.EPISODE.value
        ):
            return media_metadata
        return apply_custom_image(
            media_metadata,
            media_metadata["media_type"],
            str(media_metadata["media_id"]),
            media_metadata.get("source"),
            season_number=media_metadata.get("season_number"),
        )

    @staticmethod
    def _build_details(media_metadata):
        """Build the details dict, moving and normalizing provider-specific fields."""
        details = media_metadata.get("details", {})
        for key in (
            "tvdb_id",
            "last_episode_season",
            "next_episode_season",
            "last_issue_id",
        ):
            if key in media_metadata:
                details[key] = media_metadata.pop(key)

        # Providers return these details as formatted strings (e.g. "2-4 players"),
        # but some return lists or nulls: only non-empty strings are converted,
        # and the ones in an unexpected format are returned as they are
        converters = {
            "year": int,
            "players": lambda v: v.removesuffix(" players").split("-"),
            "playtime": lambda v: int(v.removesuffix(" min")),
            "min_age": lambda v: int(v.removesuffix("+")),
            "designers": lambda v: v.split(", "),
            "publishers": lambda v: v.split(", "),
        }
        for key, convert in converters.items():
            value = details.get(key)
            if isinstance(value, str) and value:
                with contextlib.suppress(ValueError):
                    details[key] = convert(value)
        return details

    def to_representation(self, instance):
        """Serialize the media metadata with the user consumptions and lists."""
        media_metadata = instance.get("media_metadata", {})
        user_medias = instance.get("user_medias")
        media_type = media_metadata.get("media_type")

        if media_type == MediaTypes.TV.value:
            self._process_seasons(media_metadata, instance.get("seasons"))
        elif media_type == MediaTypes.SEASON.value:
            self._process_episodes(media_metadata, instance.get("episodes"))

        media_metadata = self._apply_custom_cover(media_metadata)
        temp_media = type("TempMedia", (), media_metadata)()

        details = self._build_details(media_metadata)
        max_progress = media_metadata.get("max_progress")
        # A movie is one watch; anything else unknown stays null, so clients
        # can tell "unknown" from a real total of 1 (a one-shot, a special).
        if max_progress is None and media_type == MediaTypes.MOVIE.value:
            max_progress = 1

        return super().to_representation(
            {
                "id": user_medias[0].item_id if user_medias else None,
                "media_id": media_metadata.get("media_id"),
                "source": media_metadata.get("source"),
                "source_url": media_metadata.get("source_url"),
                "media_type": media_type,
                "title": media_metadata.pop("season_title", None)
                or media_metadata.get("title"),
                "max_progress": max_progress,
                "image": media_metadata.get("image"),
                "synopsis": media_metadata.get("synopsis"),
                "genres": media_metadata.get("genres"),
                "score": media_metadata.get("score"),
                "score_count": media_metadata.get("score_count"),
                "details": details,
                "related": media_metadata.get("related", {}),
                "external_links": media_metadata.get("external_links") or {},
                "time_to_beat": media_metadata.get("time_to_beat"),
                "item_id": temp_media,
                "parent_id": temp_media,
                "tracked": bool(user_medias),
                "consumptions_number": len(user_medias),
                "consumptions": user_medias,
                "lists": instance.get("lists", []),
            },
        )


class PaginatedMediaSerializer(serializers.Serializer):
    """Paginated response serializer for media items."""

    pagination = PaginationSerializer()
    results = MediaSerializer(many=True)


class ListSerializer(serializers.Serializer):
    """Serializer used for custom lists."""

    id = serializers.IntegerField()
    name = serializers.CharField()
    description = serializers.CharField()
    image = serializers.URLField(allow_null=True)
    owner = UserSerializer()
    collaborators = UserSerializer(many=True)
    items_count = serializers.SerializerMethodField()
    latest_update = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()

    def get_items_count(self, obj) -> int:
        """Return the number of items, annotated or counted."""
        items_count = getattr(obj, "items_count", None)
        if items_count is None:
            return obj.items.count()
        return items_count

    @extend_schema_field(UTCDateTimeField(allow_null=True))
    def get_latest_update(self, obj):
        """Return when the last item was added, annotated or queried."""
        latest_update = getattr(obj, "latest_update", None)
        if latest_update is None:
            latest_update = CustomListItem.objects.get_last_added_date(obj)
        return UTCDateTimeField().to_representation(latest_update)

    @extend_schema_field(PaginatedMediaSerializer)
    def get_items(self, _obj):
        """Return the paginated items supplied in the serializer context."""
        items = self.context.get("paginated_items")
        if items is None:
            return None

        if isinstance(items, dict) and "results" in items:
            return {
                "pagination": items.get("pagination", {}),
                "results": MixedMediaSerializer(
                    items.get("results", []),
                    many=True,
                    context={**self.context, "serialize_items_as_media": True},
                ).data,
            }
        return items


class ListSummarySerializer(ListSerializer):
    """Serializer for list responses that do not include paginated items."""

    items = None


class PaginatedListsResponseSerializer(serializers.Serializer):
    """Paginated custom lists serializer."""

    pagination = PaginationSerializer()
    results = ListSummarySerializer(many=True)


class SearchMediaSerializer(serializers.Serializer):
    """Serializer for individual media items in search results."""

    media_id = serializers.CharField()
    source = serializers.CharField()
    media_type = serializers.CharField()
    title = serializers.CharField()
    image = serializers.URLField()


class SearchResponseSerializer(serializers.Serializer):
    """Serializer for search endpoint results."""

    pagination = PaginationSerializer()
    results = SearchMediaSerializer(many=True)


class MixedMediaSerializer(serializers.Serializer):
    """Serializer that handles mixed media types by checking every item."""

    def to_representation(self, instance):
        """Detect instance type and use appropriate serializer."""
        if isinstance(instance, Item) and self.context.get("serialize_items_as_media"):
            return MediaSerializer(UntrackedMedia(instance), context=self.context).data

        instance_type = type(instance)
        serializer_class = serializer_map.get(instance_type)

        if serializer_class is None:
            msg = (
                f"No serializer found for type {instance_type}. "
                f"Supported types: {list(serializer_map.keys())}."
            )
            raise ValueError(msg)

        context = self.context or {}
        serializer = serializer_class(instance, context=context)
        return serializer.data


class RelatedResponseSerializer(serializers.Serializer):
    """Serializer for related media endpoint."""

    source = MediaSourceChoiceField()
    media_type = MediaTypeChoiceField()
    image = serializers.URLField(allow_null=True)
    media_id = serializers.CharField()
    title = serializers.CharField()


class TimelineItemSerializer(serializers.Serializer):
    """Compact serializer used for timeline entries to reduce payload size."""

    id = serializers.IntegerField()
    item_id = ItemIdField(source="item")
    parent_id = ParentIdField(source="item")
    title = serializers.CharField(source="item.title")
    image = serializers.URLField(source="item.image", allow_null=True)
    media_type = MediaTypeCompleteChoiceField(source="item.media_type")
    source = MediaSourceCompleteChoiceField(source="item.source")
    created_at = UTCDateTimeField()
    score = serializers.FloatField(allow_null=True)
    progress = serializers.IntegerField()
    progressed_at = UTCDateTimeField(allow_null=True)
    status = MediaStatusChoiceField()
    start_date = UTCDateTimeField(allow_null=True)
    end_date = UTCDateTimeField(allow_null=True)
    notes = serializers.CharField(allow_blank=True)


class StatisticsResponseSerializer(serializers.Serializer):
    """Serializer for statistics endpoint payload."""

    start_date = serializers.DateField(allow_null=True, required=False)
    end_date = serializers.DateField(allow_null=True, required=False)
    media_count = StatisticsMediaCountSerializer()
    activity_data = serializers.JSONField()
    media_type_distribution = serializers.DictField()
    score_distribution = serializers.DictField()
    top_rated = MediaSerializer(many=True)
    status_distribution = serializers.DictField()
    status_pie_chart_data = serializers.JSONField()
    timeline = serializers.DictField(child=TimelineItemSerializer(many=True))


class BaseUpdateMediaSerializer(serializers.Serializer):
    """Base serializer for updating media items with common fields.

    It only parses the request: the updates are validated by the app forms.
    """

    score = serializers.FloatField(required=False, allow_null=True)
    status = MediaStatusChoiceField()
    progress = serializers.IntegerField(required=False, allow_null=True)
    start_date = UTCDateTimeField(required=False, allow_null=True)
    end_date = UTCDateTimeField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_null=True, allow_blank=True)


class UpdateAnimeSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating anime media items."""


class UpdateBoardGameSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating board game media items."""


class UpdateBookSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating book media items."""


class UpdateComicSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating comic media items."""


# UpdateEpisodeSerializer is not a subclass of BaseUpdateMediaSerializer because only
# the end_date field is modifiable. In the future Episodes should be treated as Media
class UpdateEpisodeSerializer(serializers.Serializer):
    """Serializer for updating episode media items."""

    end_date = UTCDateTimeField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class UpdateGameSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating game media items."""


class UpdateMangaSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating manga media items."""


class UpdateMovieSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating movie media items."""

    progress = None


class UpdateSeasonSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating season media items."""

    progress = None
    start_date = None
    end_date = None


class UpdateTVSerializer(BaseUpdateMediaSerializer):
    """Serializer for updating TV media items."""

    progress = None
    start_date = None
    end_date = None


UPDATE_MEDIA_SERIALIZERS = {
    MediaTypes.ANIME.value: UpdateAnimeSerializer,
    MediaTypes.BOARDGAME.value: UpdateBoardGameSerializer,
    MediaTypes.BOOK.value: UpdateBookSerializer,
    MediaTypes.COMIC.value: UpdateComicSerializer,
    MediaTypes.GAME.value: UpdateGameSerializer,
    MediaTypes.MANGA.value: UpdateMangaSerializer,
    MediaTypes.MOVIE.value: UpdateMovieSerializer,
    MediaTypes.TV.value: UpdateTVSerializer,
}


class CreateMediaConsumptionSerializer(BaseUpdateMediaSerializer):
    """Serializer for adding a consumption to a tracked media.

    The status defaults to completed. The fields are validated by the app form
    of the media type.
    """


class CreateEpisodeConsumptionSerializer(UpdateEpisodeSerializer):
    """Serializer for adding a watch to an episode of a tracked season."""


class CreateSeasonConsumptionSerializer(CreateEpisodeConsumptionSerializer):
    """Serializer for adding a watch to the episodes of a tracked season."""

    episode_numbers = serializers.ListField(
        child=serializers.IntegerField(min_value=0),
        required=False,
        allow_empty=False,
        help_text="Only watch these episodes. Defaults to every released episode.",
    )


@extend_schema_field(OpenApiTypes.INT)
class UserManualParentField(serializers.PrimaryKeyRelatedField):
    """Primary key of a manual media of the request user, used as parent."""

    def __init__(self, model, media_type, **kwargs):  # noqa: D107
        self.model = model
        self.media_type = media_type
        super().__init__(**kwargs)

    def get_queryset(self):
        """Return the manual media of the given type owned by the request user."""
        request = self.context.get("request")
        if request is None:
            return self.model.objects.none()
        return self.model.objects.filter(
            user=request.user,
            item__source=Sources.MANUAL.value,
            item__media_type=self.media_type,
        )


@extend_schema_serializer(
    examples=[
        OpenApiExample(
            "Track new media item with provider source",
            description="Track a new media item using a provider's metadata.",
            summary="Track media with provider source",
            value={
                "source": "tmdb",
                "media_id": "12345",
            },
        ),
        OpenApiExample(
            "Track new manual media item",
            description=(
                "Track a new media item with custom metadata. Omit `media_id` and use "
                "`source: manual` to create a manual media item."
            ),
            summary="Track media with manual source",
            value={
                "source": "manual",
                "title": "My Custom Movie",
                "image": "https://example.com/poster.jpg",
                "score": 8.5,
                "status": 3,
                "progress": 1,
                "start_date": "2023-10-01T00:00:00Z",
                "end_date": "2023-10-01T00:00:00Z",
                "notes": "Watched at the festival",
            },
        ),
    ]
)
class TrackMediaSerializer(serializers.Serializer):
    """
    Serializer for tracking a new media item.

    Unified payload for creating media items. Use `source: manual` for manual items
    (omit `media_id`) or set a provider `source` and `media_id` to create from a
    provider. When using a media provider, all media data will be overwritten.

    Seasons from a provider also need the `season_number`. Tracking an episode
    from a provider adds a watch of it, with its `end_date` and `notes`, and
    tracks its season as in progress if it isn't tracked.
    """

    source = MediaSourceCompleteChoiceField()
    media_id = serializers.CharField(required=False, allow_null=True)
    title = serializers.CharField(required=False, allow_null=True)
    image = serializers.URLField(required=False, allow_null=True)
    score = serializers.FloatField(required=False, allow_null=True)
    status = MediaStatusChoiceField(required=False)
    progress = serializers.IntegerField(required=False, allow_null=True)
    start_date = UTCDateTimeField(required=False, allow_null=True)
    end_date = UTCDateTimeField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_null=True)
    season_number = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Required for seasons and episodes from a provider.",
    )
    episode_number = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Required for episodes from a provider.",
    )
    parent_tv = UserManualParentField(
        TV,
        MediaTypes.TV.value,
        required=False,
        allow_null=True,
        help_text=(
            "`consumption_id` of the manual TV show the season belongs to, "
            "required for manual seasons."
        ),
    )
    parent_season = UserManualParentField(
        Season,
        MediaTypes.SEASON.value,
        required=False,
        allow_null=True,
        help_text=(
            "`consumption_id` of the manual season the episode belongs to, "
            "required for manual episodes."
        ),
    )


serializer_map = {
    Anime: MediaSerializer,
    BasicMedia: MediaSerializer,
    BoardGame: MediaSerializer,
    Book: MediaSerializer,
    Comic: MediaSerializer,
    CustomList: ListSerializer,
    Episode: EpisodeSerializer,
    Event: EventSerializer,
    Game: MediaSerializer,
    Item: ItemSerializer,
    Manga: MediaSerializer,
    Movie: MediaSerializer,
    Season: MediaSerializer,
    TV: MediaSerializer,
}


class CastMemberSerializer(serializers.Serializer):
    """Serializer for a single cast member."""

    person_id = serializers.IntegerField()
    name = serializers.CharField()
    character = serializers.CharField(allow_null=True)
    image = serializers.URLField(allow_null=True)
    order = serializers.IntegerField(allow_null=True)
    episode_count = serializers.IntegerField(allow_null=True)


class PaginatedCastSerializer(serializers.Serializer):
    """Paginated response serializer for cast members."""

    pagination = PaginationSerializer()
    results = CastMemberSerializer(many=True)


class CrewMemberSerializer(serializers.Serializer):
    """Serializer for a single crew member."""

    person_id = serializers.IntegerField()
    name = serializers.CharField()
    department = serializers.CharField(allow_null=True)
    jobs = serializers.ListField(child=serializers.CharField())
    image = serializers.URLField(allow_null=True)
    episode_count = serializers.IntegerField(allow_null=True)


class PaginatedCrewSerializer(serializers.Serializer):
    """Paginated response serializer for crew members."""

    pagination = PaginationSerializer()
    results = CrewMemberSerializer(many=True)


class CreditSerializer(serializers.Serializer):
    """Serializer for a creator or character of a media."""

    id = serializers.CharField(allow_null=True)
    name = serializers.CharField()
    roles = serializers.ListField(child=serializers.CharField())
    image = serializers.URLField(allow_null=True)
    issue_count = serializers.IntegerField(allow_null=True)
    source_url = serializers.URLField(allow_null=True)


class PaginatedCreditsSerializer(serializers.Serializer):
    """Paginated response serializer for creators or characters."""

    pagination = PaginationSerializer()
    results = CreditSerializer(many=True)


class CompanySerializer(serializers.Serializer):
    """Serializer for a company involved in a media."""

    company_id = serializers.IntegerField()
    name = serializers.CharField()
    logo = serializers.URLField(allow_null=True)
    roles = serializers.ListField(child=serializers.CharField())


class PaginatedCompaniesSerializer(serializers.Serializer):
    """Paginated response serializer for companies."""

    pagination = PaginationSerializer()
    results = CompanySerializer(many=True)


class PersonImageSerializer(serializers.Serializer):
    """Serializer for a single person image."""

    image = serializers.URLField()
    original = serializers.URLField()
    width = serializers.IntegerField(allow_null=True)
    height = serializers.IntegerField(allow_null=True)
    aspect_ratio = serializers.FloatField(allow_null=True)
    vote_average = serializers.FloatField(allow_null=True)
    vote_count = serializers.IntegerField(allow_null=True)


class PaginatedPersonImagesSerializer(serializers.Serializer):
    """Paginated response serializer for person images."""

    pagination = PaginationSerializer()
    results = PersonImageSerializer(many=True)


class MediaImageSerializer(PersonImageSerializer):
    """Serializer for a single media image."""

    language = serializers.CharField(allow_null=True)
    source = serializers.CharField(
        help_text=(
            "Where the image comes from: the media source, or an extra artwork "
            "source (fanart, anilist, mangadex)."
        ),
    )


class MediaImagesResponseSerializer(serializers.Serializer):
    """Serializer for media images endpoint."""

    posters = MediaImageSerializer(many=True)
    backdrops = MediaImageSerializer(many=True)
    screenshots = MediaImageSerializer(many=True)
    logos = MediaImageSerializer(many=True)


class CoverSerializer(serializers.Serializer):
    """Serializer for the cover of a media."""

    image = serializers.URLField(
        allow_null=True,
        help_text="Cover shown for the media, the custom one if set.",
    )
    custom_image = serializers.URLField(
        allow_null=True,
        help_text="Custom cover chosen for the media, null if none.",
    )


class CoverUpdateSerializer(serializers.Serializer):
    """Serializer for setting a custom cover."""

    image = serializers.URLField(
        help_text=(
            "URL of one of the images returned by the media images endpoint, "
            "either its `image` or `original` URL."
        ),
    )


class SearchPersonSerializer(serializers.Serializer):
    """Serializer for individual people in search results."""

    person_id = serializers.IntegerField()
    source = MediaSourceChoiceField()
    name = serializers.CharField()
    image = serializers.URLField(allow_null=True)
    known_for_department = serializers.CharField(allow_null=True)
    known_for = RelatedResponseSerializer(many=True)


class SearchPeopleResponseSerializer(serializers.Serializer):
    """Serializer for people search endpoint results."""

    pagination = PaginationSerializer()
    results = SearchPersonSerializer(many=True)


class PersonSerializer(serializers.Serializer):
    """Serializer for person details."""

    person_id = serializers.IntegerField()
    source = MediaSourceChoiceField()
    source_url = serializers.URLField()
    name = serializers.CharField()
    image = serializers.URLField(allow_null=True)
    biography = serializers.CharField(allow_null=True)
    birthday = serializers.DateField(allow_null=True)
    deathday = serializers.DateField(allow_null=True)
    place_of_birth = serializers.CharField(allow_null=True)
    known_for_department = serializers.CharField(allow_null=True)
    also_known_as = serializers.ListField(child=serializers.CharField())
    homepage = serializers.URLField(allow_null=True)
    external_links = serializers.DictField(child=serializers.URLField())


class KnownForSerializer(serializers.Serializer):
    """Serializer for a media a person is known for."""

    source = MediaSourceChoiceField()
    media_type = MediaTypeChoiceField()
    media_id = serializers.CharField()
    title = serializers.CharField()
    image = serializers.URLField(allow_null=True)
    character = serializers.CharField(allow_null=True)
    departments = serializers.ListField(child=serializers.CharField())
    jobs = serializers.ListField(child=serializers.CharField())
    release_date = serializers.DateField(allow_null=True)
    episode_count = serializers.IntegerField(allow_null=True)


class PaginatedKnownForSerializer(serializers.Serializer):
    """Paginated response serializer for known for media."""

    pagination = PaginationSerializer()
    results = KnownForSerializer(many=True)


class WatchProviderSerializer(serializers.Serializer):
    """Serializer for a single watch provider."""

    provider_id = serializers.IntegerField()
    provider_name = serializers.CharField()
    image = serializers.URLField(allow_null=True)
    display_priority = serializers.IntegerField(allow_null=True)


class WatchProvidersResponseSerializer(serializers.Serializer):
    """Serializer for watch providers endpoint."""

    region = serializers.CharField()
    link = serializers.URLField(allow_null=True)
    no_charge = WatchProviderSerializer(many=True)
    paid = WatchProviderSerializer(many=True)
