import logging
import uuid

from django.apps import apps
from django.conf import settings
from django.core.validators import (
    DecimalValidator,
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import (
    CheckConstraint,
    Count,
    F,
    Max,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    UniqueConstraint,
    Window,
)
from django.db.models.functions import Cast, Coalesce, Lower, RowNumber
from django.utils import timezone, translation
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext_lazy
from model_utils import FieldTracker
from model_utils.fields import MonitorField
from simple_history.models import HistoricalRecords
from simple_history.utils import bulk_create_with_history, bulk_update_with_history

import app
import events
import users
from app import providers
from app.mixins import CalendarTriggerMixin

logger = logging.getLogger(__name__)


class Sources(models.TextChoices):
    """Choices for the source of the item."""

    TMDB = "tmdb", "The Movie Database"
    MAL = "mal", "MyAnimeList"
    ANILIST = "anilist", "AniList"
    MANGAUPDATES = "mangaupdates", "MangaUpdates"
    IGDB = "igdb", "Internet Game Database"
    OPENLIBRARY = "openlibrary", "Open Library"
    HARDCOVER = "hardcover", "Hardcover"
    COMICVINE = "comicvine", "Comic Vine"
    BGG = "bgg", "BoardGameGeek"
    MANUAL = "manual", _("Manual")


class MediaTypes(models.TextChoices):
    """Choices for the media type of the item."""

    TV = "tv", _("TV Show")
    SEASON = "season", _("TV Season")
    EPISODE = "episode", _("Episode")
    MOVIE = "movie", _("Movie")
    ANIME = "anime", _("Anime")
    MANGA = "manga", _("Manga")
    GAME = "game", _("Game")
    BOOK = "book", _("Book")
    COMIC = "comic", _("Comic")
    BOARDGAME = "boardgame", _("Boardgame")


# Parts of a show rather than sections of their own.
CHILD_TYPES = (MediaTypes.SEASON.value, MediaTypes.EPISODE.value)


class Item(CalendarTriggerMixin, models.Model):
    """Model to store basic information about media items."""

    # limited by uuid for manual entries
    media_id = models.CharField(max_length=36)
    source = models.CharField(
        max_length=20,
        choices=Sources,
    )
    media_type = models.CharField(
        max_length=10,
        choices=MediaTypes,
        default=MediaTypes.MOVIE.value,
    )
    title = models.TextField()
    # A name the owner chose; it wins over whatever a sync or import brings.
    custom_title = models.TextField(blank=True, default="")
    image = models.URLField()  # if add default, custom media entry will show the value
    # A cover the owner chose; like custom_title it wins over any sync.
    custom_image = models.URLField(blank=True, default="")
    season_number = models.PositiveIntegerField(null=True, blank=True)
    episode_number = models.PositiveIntegerField(null=True, blank=True)
    # Games: the systems it runs on as ",windows,linux," (see app/platforms.py)
    oses = models.CharField(max_length=120, blank=True, default="")
    # Anime: provider format (Anime, Movie, OVA ...), see app/anime_format.py
    format = models.CharField(max_length=30, blank=True, default="")
    # Titles in other languages from the provider: {"en": ..., "original": ...}
    alt_titles = models.JSONField(blank=True, default=dict)

    class Meta:
        """Meta options for the model."""

        constraints = [
            # Ensures items without season/episode numbers are unique
            UniqueConstraint(
                fields=["media_id", "source", "media_type"],
                condition=Q(season_number__isnull=True, episode_number__isnull=True),
                name="unique_item_without_season_episode",
            ),
            # Ensures seasons are unique within a show
            UniqueConstraint(
                fields=["media_id", "source", "media_type", "season_number"],
                condition=Q(season_number__isnull=False, episode_number__isnull=True),
                name="unique_item_with_season",
            ),
            # Ensures episodes are unique within a season
            UniqueConstraint(
                fields=[
                    "media_id",
                    "source",
                    "media_type",
                    "season_number",
                    "episode_number",
                ],
                condition=Q(season_number__isnull=False, episode_number__isnull=False),
                name="unique_item_with_season_episode",
            ),
            # Enforces that season items must have a season number but no episode number
            CheckConstraint(
                condition=Q(
                    media_type=MediaTypes.SEASON.value,
                    season_number__isnull=False,
                    episode_number__isnull=True,
                )
                | ~Q(media_type=MediaTypes.SEASON.value),
                name="season_number_required_for_season",
            ),
            # Enforces that episode items must have both season and episode numbers
            CheckConstraint(
                condition=Q(
                    media_type=MediaTypes.EPISODE.value,
                    season_number__isnull=False,
                    episode_number__isnull=False,
                )
                | ~Q(media_type=MediaTypes.EPISODE.value),
                name="season_and_episode_required_for_episode",
            ),
            # Prevents season/episode numbers from being set on non-TV media types
            CheckConstraint(
                condition=Q(
                    ~Q(
                        media_type__in=[
                            MediaTypes.SEASON.value,
                            MediaTypes.EPISODE.value,
                        ],
                    ),
                    season_number__isnull=True,
                    episode_number__isnull=True,
                )
                | Q(media_type__in=[MediaTypes.SEASON.value, MediaTypes.EPISODE.value]),
                name="no_season_episode_for_other_types",
            ),
            # Validate source choices
            CheckConstraint(
                condition=Q(source__in=Sources.values),
                name="%(app_label)s_%(class)s_source_valid",
            ),
            # Validate media_type choices
            CheckConstraint(
                condition=Q(media_type__in=MediaTypes.values),
                name="%(app_label)s_%(class)s_media_type_valid",
            ),
        ]
        ordering = ["media_id"]

    def __str__(self):
        """Return the name of the item."""
        name = self.title
        if self.season_number is not None:
            name += f" S{self.season_number}"
            if self.episode_number is not None:
                name += f"E{self.episode_number}"
        return name

    def save(self, *args, **kwargs):
        """Keep a chosen name and cover over the provider's."""
        for chosen, shown in (("custom_title", "title"), ("custom_image", "image")):
            value = getattr(self, chosen)
            if value and getattr(self, shown) != value:
                setattr(self, shown, value)
                fields = kwargs.get("update_fields")
                if fields is not None:
                    kwargs["update_fields"] = {*fields, shown}
        super().save(*args, **kwargs)

    @classmethod
    def generate_manual_id(cls):
        """Generate a new ID for manual items.

        Uses a UUID to ensure uniqueness.
        """
        return str(uuid.uuid4())

    def fetch_releases(self, delay):
        """Fetch releases for the item."""
        if self._disable_calendar_triggers:
            return

        if self.media_type == MediaTypes.SEASON.value:
            # Get or create the TV item for this season
            try:
                tv_item = Item.objects.get(
                    media_id=self.media_id,
                    source=self.source,
                    media_type=MediaTypes.TV.value,
                )
            except Item.DoesNotExist:
                # Get metadata for the TV show
                tv_metadata = providers.services.get_media_metadata(
                    MediaTypes.TV.value,
                    self.media_id,
                    self.source,
                )
                tv_item = Item.objects.create(
                    media_id=self.media_id,
                    source=self.source,
                    media_type=MediaTypes.TV.value,
                    title=tv_metadata["title"],
                    image=tv_metadata["image"],
                )
                logger.info("Created TV item %s for season %s", tv_item, self)

            # Process the TV item instead of the season
            items_to_process = [tv_item]
        else:
            items_to_process = [self]

        if delay:
            events.tasks.reload_calendar.delay(items_to_process=items_to_process)
        else:
            events.tasks.reload_calendar(items_to_process=items_to_process)


def _released(model):
    """Release date of an entry: the work's own, else its first calendar event."""
    kind = model.__name__.lower()
    rows = events.models.Event.objects.filter(
        item__source=OuterRef("item__source"),
        item__media_id=OuterRef("item__media_id"),
        item__media_type="season" if kind == "tv" else kind,
        datetime__year__lt=9999,  # the "date unknown" sentinel
    )
    if kind == "season":
        rows = rows.filter(item__season_number=OuterRef("item__season_number"))
    first = rows.order_by("datetime").values("datetime")[:1]
    return Coalesce(
        "item__work__first_release_date",
        Cast(Subquery(first), models.DateField()),
    )


class MediaManager(models.Manager):
    """Custom manager for media models."""

    def get_historical_models(self):
        """Return list of historical model names."""
        return [f"historical{media_type}" for media_type in MediaTypes.values]

    def get_media_list(self, user, media_type, status_filter, sort_filter, search=None):
        """Get media list based on filters, sorting and search."""
        model = apps.get_model(app_label="app", model_name=media_type)
        queryset = model.objects.filter(user=user.id)

        if status_filter != users.models.MediaStatusChoices.ALL:
            queryset = queryset.filter(status=status_filter)

        if search:
            search_filter = Q(item__title__icontains=search)
            if any(field.name == "notes" for field in model._meta.get_fields()):
                search_filter |= Q(notes__icontains=search)
            queryset = queryset.filter(search_filter)

        queryset = queryset.annotate(
            repeats=Window(
                expression=Count("id"),
                partition_by=[F("item")],
            ),
            row_number=Window(
                expression=RowNumber(),
                partition_by=[F("item")],
                order_by=F("created_at").desc(),
            ),
        ).filter(row_number=1)

        queryset = queryset.select_related("item")
        queryset = self._apply_prefetch_related(queryset, media_type)

        if sort_filter:
            return self._sort_media_list(queryset, sort_filter, media_type)
        return queryset

    def _apply_prefetch_related(self, queryset, media_type):
        """Apply appropriate prefetch_related based on media type."""
        # Apply media-specific prefetches
        if media_type == MediaTypes.TV.value:
            return queryset.prefetch_related(
                Prefetch(
                    "seasons",
                    queryset=Season.objects.select_related("item"),
                ),
                Prefetch(
                    "seasons__episodes",
                    queryset=Episode.objects.select_related("item"),
                ),
            )

        base_queryset = queryset.prefetch_related(
            Prefetch(
                "item__event_set",
                queryset=events.models.Event.objects.all(),
                to_attr="prefetched_events",
            ),
        )

        if media_type == MediaTypes.SEASON.value:
            return base_queryset.prefetch_related(
                Prefetch(
                    "episodes",
                    queryset=Episode.objects.select_related("item"),
                ),
            )

        return base_queryset

    def _sort_media_list(self, queryset, sort_filter, media_type=None):
        """Sort media list using SQL sorting with annotations for calculated fields."""
        if sort_filter in ("date_added", "release_date"):
            newest = F("created_at")
            if sort_filter == "release_date":
                queryset = queryset.annotate(released=_released(queryset.model))
                newest = F("released")
            return queryset.order_by(newest.desc(nulls_last=True), Lower("item__title"))
        if media_type == MediaTypes.TV.value:
            return self._sort_tv_media_list(queryset, sort_filter)
        if media_type == MediaTypes.SEASON.value:
            return self._sort_season_media_list(queryset, sort_filter)

        return self._sort_generic_media_list(queryset, sort_filter)

    def _sort_tv_media_list(self, queryset, sort_filter):
        """Sort TV media list based on the sort criteria."""
        if sort_filter == "start_date":
            # Annotate with the minimum start_date from related seasons/episodes
            queryset = queryset.annotate(
                calculated_start_date=models.Min(
                    "seasons__episodes__end_date",
                    filter=models.Q(seasons__item__season_number__gt=0),
                ),
            )
            return queryset.order_by(
                models.F("calculated_start_date").asc(nulls_last=True),
                models.functions.Lower("item__title"),
            )

        if sort_filter == "end_date":
            # Annotate with the maximum end_date from related seasons/episodes
            queryset = queryset.annotate(
                calculated_end_date=models.Max(
                    "seasons__episodes__end_date",
                    filter=models.Q(seasons__item__season_number__gt=0),
                ),
            )
            return queryset.order_by(
                models.F("calculated_end_date").desc(nulls_last=True),
                models.functions.Lower("item__title"),
            )

        if sort_filter == "progress":
            # Annotate with the sum of episodes watched (excluding season 0)
            queryset = queryset.annotate(
                # Count episodes in regular seasons (season_number > 0)
                calculated_progress=models.Count(
                    "seasons__episodes",
                    filter=models.Q(seasons__item__season_number__gt=0),
                ),
            )
            return queryset.order_by(
                "-calculated_progress",
                models.functions.Lower("item__title"),
            )

        # Default to generic sorting
        return self._sort_generic_media_list(queryset, sort_filter)

    def _sort_season_media_list(self, queryset, sort_filter):
        """Sort Season media list based on the sort criteria."""
        if sort_filter == "start_date":
            # Annotate with the minimum end_date from related episodes
            queryset = queryset.annotate(
                calculated_start_date=models.Min("episodes__end_date"),
            )
            return queryset.order_by(
                models.F("calculated_start_date").asc(nulls_last=True),
                models.functions.Lower("item__title"),
            )

        if sort_filter == "end_date":
            # Annotate with the maximum end_date from related episodes
            queryset = queryset.annotate(
                calculated_end_date=models.Max("episodes__end_date"),
            )
            return queryset.order_by(
                models.F("calculated_end_date").desc(nulls_last=True),
                models.functions.Lower("item__title"),
            )

        if sort_filter == "progress":
            # Annotate with the maximum episode number
            queryset = queryset.annotate(
                calculated_progress=models.Max("episodes__item__episode_number"),
            )
            return queryset.order_by(
                "-calculated_progress",
                models.functions.Lower("item__title"),
            )

        # Default to generic sorting
        return self._sort_generic_media_list(queryset, sort_filter)

    def _sort_generic_media_list(self, queryset, sort_filter):
        """Apply generic sorting logic for all media types."""
        # Handle sorting by date fields with special null handling
        if sort_filter in ("start_date", "end_date"):
            # For start_date, sort ascending (earliest first)
            if sort_filter == "start_date":
                return queryset.order_by(
                    models.F(sort_filter).asc(nulls_last=True),
                    models.functions.Lower("item__title"),
                )
            # For other date fields, sort descending (latest first)
            return queryset.order_by(
                models.F(sort_filter).desc(nulls_last=True),
                models.functions.Lower("item__title"),
            )

        # Handle sorting by Item fields
        item_fields = [f.name for f in Item._meta.fields]
        if sort_filter in item_fields:
            if sort_filter == "title":
                # Case-insensitive title sorting
                return queryset.order_by(models.functions.Lower("item__title"))
            # Default sorting for other Item fields
            return queryset.order_by(
                f"-item__{sort_filter}",
                models.functions.Lower("item__title"),
            )

        # Default sorting by media field
        return queryset.order_by(
            models.F(sort_filter).desc(nulls_last=True),
            models.functions.Lower("item__title"),
        )

    def get_home_status(
        self,
        user,
        status,
        sort_by,
        items_limit=None,
        specific_media_type=None,
    ):
        """Get a home media list for a specific status grouped by media type."""
        list_by_type = {}
        media_types = self._get_media_types_to_process(user, specific_media_type)

        for media_type in media_types:
            # Get base media list for the requested status
            media_list = self.get_media_list(
                user=user,
                media_type=media_type,
                status_filter=status,
                sort_filter=None,
            )

            sql_sorts = {
                users.models.HomeSortChoices.UPCOMING,
                users.models.HomeSortChoices.RECENT,
                users.models.HomeSortChoices.TITLE,
            }
            has_progressed_at = any(
                field.name == "progressed_at" for field in media_list.model._meta.fields
            )
            if items_limit is not None and sort_by in sql_sorts and has_progressed_at:
                # Fast path: order and slice in SQL so only one page of rows
                # becomes model instances (the full list can be thousands).
                total_count = media_list.count()
                if not total_count:
                    continue
                ordered = self._order_home_queryset(media_list, sort_by)
                if specific_media_type:
                    paginated_list = list(ordered[items_limit:])
                else:
                    paginated_list = list(ordered[:items_limit])
                self.annotate_max_progress(paginated_list, media_type)
                self._annotate_next_event(paginated_list)
                list_by_type[media_type] = {
                    "items": paginated_list,
                    "total": total_count,
                }
                continue

            if not media_list:
                continue

            # Annotate with max_progress and next_event
            self.annotate_max_progress(media_list, media_type)
            self._annotate_next_event(media_list)

            # Sort the media list
            sorted_list = self._sort_home_media(media_list, sort_by)

            # Apply pagination
            total_count = len(sorted_list)
            if items_limit is None:
                paginated_list = sorted_list
            elif specific_media_type:
                paginated_list = sorted_list[items_limit:]
            else:
                paginated_list = sorted_list[:items_limit]

            list_by_type[media_type] = {
                "items": paginated_list,
                "total": total_count,
            }

        return list_by_type

    def _order_home_queryset(self, queryset, sort_by):
        """Order a home queryset in SQL like _sort_home_media does in Python."""
        recent = Coalesce("progressed_at", "created_at")
        if sort_by == users.models.HomeSortChoices.TITLE:
            return queryset.order_by(Lower("item__title"), recent.desc())
        if sort_by == users.models.HomeSortChoices.UPCOMING:
            next_event = events.models.Event.objects.filter(
                item_id=OuterRef("item_id"),
                datetime__gt=timezone.now(),
            ).order_by("datetime")
            return queryset.annotate(
                next_event_datetime=Subquery(next_event.values("datetime")[:1]),
            ).order_by(
                F("next_event_datetime").asc(nulls_last=True),
                recent.desc(),
                Lower("item__title"),
            )
        return queryset.order_by(recent.desc(), Lower("item__title"))

    def _get_media_types_to_process(self, user, specific_media_type):
        """Determine which media types to process based on user settings."""
        if specific_media_type:
            return [specific_media_type]

        # Get active types excluding TV
        return [
            media_type
            for media_type in user.get_active_media_types()
            if media_type != MediaTypes.TV.value
        ]

    def _annotate_next_event(self, media_list):
        """Annotate next_event for media items."""
        current_time = timezone.now()

        for media in media_list:
            # Get future events sorted by datetime
            future_events = sorted(
                [
                    event
                    for event in getattr(media.item, "prefetched_events", [])
                    if event.datetime > current_time
                ],
                key=lambda e: e.datetime,
            )

            media.next_event = future_events[0] if future_events else None

    def _sort_home_media(self, media_list, sort_by):
        """Sort home media based on the selected sort criteria."""
        # Define primary sort functions based on sort_by
        primary_sort_functions = {
            users.models.HomeSortChoices.UPCOMING: lambda x: (
                x.next_event is None,
                x.next_event.datetime if x.next_event else None,
            ),
            users.models.HomeSortChoices.RECENT: lambda x: (
                -timezone.datetime.timestamp(
                    x.progressed_at if x.progressed_at is not None else x.created_at,
                )
            ),
            users.models.HomeSortChoices.COMPLETION: lambda x: (
                x.max_progress is None,
                -(
                    x.progress / x.max_progress * 100
                    if x.max_progress and x.max_progress > 0
                    else 0
                ),
            ),
            users.models.HomeSortChoices.EPISODES_LEFT: lambda x: (
                x.max_progress is None,
                (x.max_progress - x.progress if x.max_progress else 0),
            ),
            users.models.HomeSortChoices.TITLE: lambda x: x.item.title.lower(),
        }

        primary_sort_function = primary_sort_functions[sort_by]

        return sorted(
            media_list,
            key=lambda x: (
                primary_sort_function(x),
                -timezone.datetime.timestamp(
                    x.progressed_at if x.progressed_at is not None else x.created_at,
                ),
                x.item.title.lower(),
            ),
        )

    def annotate_max_progress(self, media_list, media_type):
        """Annotate max_progress for all media items."""
        current_datetime = timezone.now()

        if media_type == MediaTypes.MOVIE.value:
            for media in media_list:
                media.max_progress = 1
            return

        if media_type == MediaTypes.TV.value:
            self._annotate_tv_released_episodes(media_list, current_datetime)
            return

        # For other media types, calculate max_progress from events
        # Create a dictionary mapping item_id to max content_number
        max_progress_dict = {}

        item_ids = [media.item.id for media in media_list]

        # Fetch all relevant events in a single query
        events_data = events.models.Event.objects.filter(
            item_id__in=item_ids,
            datetime__lte=current_datetime,
        ).values("item_id", "content_number")

        # Process events to find max content number per item
        for event in events_data:
            item_id = event["item_id"]
            content_number = event["content_number"]
            if content_number is not None:
                current_max = max_progress_dict.get(item_id, 0)
                max_progress_dict[item_id] = max(current_max, content_number)

        for media in media_list:
            media.max_progress = max_progress_dict.get(media.item.id)

    def _annotate_tv_released_episodes(self, tv_list, current_datetime):
        """Annotate TV shows with the number of released episodes."""
        # Prefetch all relevant events in one query
        released_events = events.models.Event.objects.filter(
            item__media_id__in=[tv.item.media_id for tv in tv_list],
            item__source=tv_list[0].item.source if tv_list else None,
            item__media_type=MediaTypes.SEASON.value,
            item__season_number__gt=0,
            datetime__lte=current_datetime,
            content_number__isnull=False,
        ).select_related("item")

        # Create a dictionary to store max episode numbers per season per show
        released_episodes = {}

        for event in released_events:
            media_id = event.item.media_id
            season_number = event.item.season_number
            episode_number = event.content_number

            if media_id not in released_episodes:
                released_episodes[media_id] = {}

            if (
                season_number not in released_episodes[media_id]
                or episode_number > released_episodes[media_id][season_number]
            ):
                released_episodes[media_id][season_number] = episode_number

        # Calculate total released episodes per TV show
        for tv in tv_list:
            tv_episodes = released_episodes.get(tv.item.media_id, {})
            tv.max_progress = sum(tv_episodes.values()) if tv_episodes else 0

    def fetch_media_for_items(self, media_types, item_ids, user, status_filter=None):
        """Fetch media objects for given items, optionally filtering by status.

        Args:
            media_types: Iterable of media type strings to query
            item_ids: QuerySet or list of item IDs to fetch media for
            user: User to filter media by
            status_filter: Optional status value to filter by

        Returns:
            dict mapping item_id to media object
        """
        media_by_item_id = {}

        for media_type in media_types:
            model = apps.get_model("app", media_type)

            if media_type == MediaTypes.EPISODE.value:
                filter_kwargs = {
                    "item__in": item_ids,
                    "related_season__user": user,
                }
                if status_filter:
                    filter_kwargs["related_season__status"] = status_filter
            else:
                filter_kwargs = {
                    "item__in": item_ids,
                    "user": user,
                }
                if status_filter:
                    filter_kwargs["status"] = status_filter

            queryset = model.objects.filter(**filter_kwargs).select_related("item")
            queryset = self._apply_prefetch_related(queryset, media_type)
            self.annotate_max_progress(queryset, media_type)

            for entry in queryset:
                media_by_item_id.setdefault(entry.item_id, entry)

        return media_by_item_id

    def get_media(
        self,
        user,
        media_type,
        instance_id,
    ):
        """Get user media object given the media type and item."""
        model = apps.get_model(app_label="app", model_name=media_type)
        params = self._get_media_params(
            user,
            media_type,
            instance_id,
        )

        return model.objects.get(**params)

    def get_media_prefetch(
        self,
        user,
        media_type,
        instance_id,
    ):
        """Get user media object with prefetch_related applied."""
        model = apps.get_model(app_label="app", model_name=media_type)
        params = self._get_media_params(
            user,
            media_type,
            instance_id,
        )

        queryset = model.objects.filter(**params)

        queryset = self._apply_prefetch_related(queryset, media_type)
        media = queryset.get()
        self.annotate_max_progress([media], media_type)

        return media

    def _get_media_params(
        self,
        user,
        media_type,
        instance_id,
    ):
        """Get the common filter parameters for media queries."""
        params = {"id": instance_id}

        if media_type == MediaTypes.EPISODE.value:
            params["related_season__user"] = user
        else:
            params["user"] = user

        return params

    def filter_media(
        self,
        user,
        media_id,
        media_type,
        source,
        season_number=None,
        episode_number=None,
    ):
        """Filter media objects based on parameters."""
        model = apps.get_model(app_label="app", model_name=media_type)
        params = self._filter_media_params(
            media_type,
            media_id,
            source,
            user,
            season_number,
            episode_number,
        )

        return model.objects.filter(**params)

    def filter_media_prefetch(
        self,
        user,
        media_id,
        media_type,
        source,
        season_number=None,
        episode_number=None,
    ):
        """Filter user media object with prefetch_related applied."""
        queryset = self.filter_media(
            user,
            media_id,
            media_type,
            source,
            season_number,
            episode_number,
        ).select_related("item")
        queryset = self._apply_prefetch_related(queryset, media_type)
        self.annotate_max_progress(queryset, media_type)

        return queryset

    def get_serie_seasons(
        self,
        user,
        media_id,
        source,
        season_numbers=None,
    ):
        """Return tracked season consumptions for a show."""
        queryset = Season.objects.filter(
            item__media_type=MediaTypes.SEASON.value,
            item__source=source,
            item__media_id=media_id,
            user=user,
        )

        if season_numbers is not None:
            season_numbers = [number for number in season_numbers if number is not None]
            if not season_numbers:
                return queryset.none()
            queryset = queryset.filter(item__season_number__in=season_numbers)

        queryset = self._apply_prefetch_related(
            queryset.select_related("item"),
            MediaTypes.SEASON.value,
        )
        self.annotate_max_progress(queryset, MediaTypes.SEASON.value)

        return queryset

    def get_serie_season_lists_by_number(self, user, tracked_seasons):
        """Return a dictionary mapping season numbers to their list memberships."""
        tracked_seasons = list(tracked_seasons)
        if user is None or not tracked_seasons:
            return {}

        custom_list_item_model = apps.get_model(
            app_label="lists",
            model_name="customlistitem",
        )
        lists_by_item_id = custom_list_item_model.objects.get_user_item_lists_map(
            user,
            [tracked.item_id for tracked in tracked_seasons],
        )

        lists_by_number = {}
        for tracked in tracked_seasons:
            season_number = getattr(tracked.item, "season_number", None)
            if season_number is None:
                continue
            lists_by_number[season_number] = lists_by_item_id.get(tracked.item_id, [])

        return lists_by_number

    def get_season_episodes(
        self,
        user,
        media_id,
        source,
        season_number=None,
        episode_numbers=None,
    ):
        """Return tracked episode consumptions for a show."""
        queryset = self.filter_media_prefetch(
            user,
            media_id,
            MediaTypes.EPISODE.value,
            source,
            season_number=season_number,
        )

        if episode_numbers is not None:
            episode_numbers = [
                number for number in episode_numbers if number is not None
            ]
            if not episode_numbers:
                return queryset.none()
            queryset = queryset.filter(item__episode_number__in=episode_numbers)

        return queryset

    def get_season_episode_lists_by_number(self, user, tracked_episodes):
        """Return a dictionary mapping episode numbers to their list memberships."""
        tracked_episodes = list(tracked_episodes)
        if user is None or not tracked_episodes:
            return {}

        custom_list_item_model = apps.get_model(
            app_label="lists",
            model_name="customlistitem",
        )
        lists_by_item_id = custom_list_item_model.objects.get_user_item_lists_map(
            user,
            [tracked.item_id for tracked in tracked_episodes],
        )

        lists_by_number = {}
        for tracked in tracked_episodes:
            episode_number = getattr(tracked.item, "episode_number", None)
            if episode_number is None:
                continue
            lists_by_number[episode_number] = lists_by_item_id.get(tracked.item_id, [])

        return lists_by_number

    def _filter_media_params(
        self,
        media_type,
        media_id,
        source,
        user,
        season_number=None,
        episode_number=None,
    ):
        """Get the common filter parameters for media queries."""
        params = {
            "item__media_type": media_type,
            "item__source": source,
            "item__media_id": media_id,
        }

        if media_type == MediaTypes.SEASON.value:
            params["item__season_number"] = season_number
            params["user"] = user
        elif media_type == MediaTypes.EPISODE.value:
            if season_number is not None:
                params["item__season_number"] = season_number
            if episode_number is not None:
                params["item__episode_number"] = episode_number
            params["related_season__user"] = user
        else:
            params["user"] = user

        return params


class Status(models.TextChoices):
    """Choices for item status."""

    COMPLETED = "Completed", _("Completed")
    IN_PROGRESS = "In progress", _("In Progress")
    PLANNING = "Planning", _("Planning")
    PAUSED = "Paused", _("Paused")
    DROPPED = "Dropped", _("Dropped")
    BACKLOG = "Backlog", _("Backlog")
    WISHLIST = "Wishlist", _("Wishlist")
    OWNED = "Owned", _("Owned, not planned")
    AVAILABLE = "Available", _("Available, not planned")
    ENDLESS = "Endless", _("Endless")
    ACTIVE = "Active", _("Active")
    LAPSED = "Lapsed", _("Lapsed")
    RETIRED = "Retired", _("Retired")


# Statuses that never carry an end date: nothing has finished.
NO_END_STATUSES = frozenset(
    {
        Status.PLANNING.value,
        Status.BACKLOG.value,
        Status.WISHLIST.value,
        Status.OWNED.value,
        Status.AVAILABLE.value,
        Status.ENDLESS.value,
        Status.ACTIVE.value,
        Status.LAPSED.value,
    }
)


DATE_PRECISIONS = (
    ("", _("Exact date")),
    ("year", _("About (year only)")),
    ("unknown", _("Date unknown")),
)


class UserMessageLevel(models.TextChoices):
    """Choices for persistent user messages."""

    SUCCESS = "success", _("Success")
    WARNING = "warning", _("Warning")
    ERROR = "error", _("Error")
    INFO = "info", _("Info")


class UserMessage(models.Model):
    """Persistent user notification shown in the toast UI."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    level = models.CharField(
        max_length=20,
        choices=UserMessageLevel,
        default=UserMessageLevel.INFO,
    )
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    shown_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        """Meta options for the model."""

        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["user", "shown_at"],
                name="app_umsg_user_shown_idx",
            ),
        ]

    def __str__(self):
        """Return the message text."""
        return self.message

    @property
    def tags(self):
        """Return a Django-messages-compatible level tag."""
        return self.level


class Media(models.Model):
    """Abstract model for all media types."""

    history = HistoricalRecords(
        cascade_delete_history=True,
        inherit=True,
        excluded_fields=[
            "item",
            "progressed_at",
            "show_parts",  # a display choice, not tracking history
            "user",
            "related_tv",
            "created_at",
        ],
    )

    created_at = models.DateTimeField(auto_now_add=True)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    score = models.DecimalField(
        null=True,
        blank=True,
        max_digits=3,
        decimal_places=1,
        validators=[
            DecimalValidator(3, 1),
            MinValueValidator(0),
            MaxValueValidator(10),
        ],
    )
    progress = models.PositiveIntegerField(default=0)
    progressed_at = MonitorField(monitor="progress")
    status = models.CharField(
        max_length=20,
        choices=Status,
        default=Status.COMPLETED.value,
    )
    start_date = models.DateTimeField(null=True, blank=True)
    end_date = models.DateTimeField(null=True, blank=True)
    # "" is an exact date; "year" keeps 1 July of a remembered year in that date.
    # date_precision describes end_date, start_precision describes start_date.
    date_precision = models.CharField(
        max_length=7, blank=True, default="", choices=DATE_PRECISIONS
    )
    start_precision = models.CharField(
        max_length=7, blank=True, default="", choices=DATE_PRECISIONS
    )
    notes = models.TextField(blank=True, default="")

    class Meta:
        """Meta options for the model."""

        abstract = True
        ordering = ["user", "item", "-created_at"]

    def __str__(self):
        """Return the title of the media."""
        return self.item.__str__()

    def save(self, *args, **kwargs):
        """Save the media instance."""
        if self.tracker.has_changed("progress"):
            self.process_progress()

        if self.tracker.has_changed("status"):
            self.process_status()
            if self.status in NO_END_STATUSES:
                self.end_date = None

        # a date that was filled in since is no longer unknown
        # (precision first: on TV and seasons the dates are computed properties)
        if self.start_precision == "unknown" and self.start_date:
            self.start_precision = ""
        if self.date_precision == "unknown" and self.end_date:
            self.date_precision = ""

        super().save(*args, **kwargs)

    def create_user_message(self, message, level, **params):
        """Create a persistent user notification."""
        with translation.override(self.user.language):
            message = message % {"title": str(self), **params}

        logger.info("Creating user message for %s: %s", self.user, message)

        UserMessage.objects.create(
            user=self.user,
            level=level,
            message=message,
        )

    def process_progress(self):
        """Update fields depending on the progress of the media."""
        if self.progress < 0:
            self.progress = 0
        elif self.status == Status.IN_PROGRESS.value:
            max_progress = providers.services.get_media_metadata(
                self.item.media_type,
                self.item.media_id,
                self.item.source,
            )["max_progress"]

            if max_progress:
                self.progress = min(self.progress, max_progress)

                if self.progress == max_progress:
                    self.status = Status.COMPLETED.value

                    # a form that asks "today?" and got no is not a finish today
                    if getattr(self, "watched_today", None) is not False:
                        now = timezone.now().replace(second=0, microsecond=0)
                        self.end_date = now
                        self.date_precision = ""

    def process_status(self):
        """Update fields depending on the status of the media."""
        if self.status == Status.COMPLETED.value:
            max_progress = providers.services.get_media_metadata(
                self.item.media_type,
                self.item.media_id,
                self.item.source,
            )["max_progress"]

            if max_progress:
                self.progress = max_progress

        self.item.fetch_releases(delay=True)

    @property
    def formatted_score(self):
        """Return as int if score is 10.0 or 0.0, otherwise show decimal."""
        if self.score is not None:
            max_score = 10
            min_score = 0
            if self.score in (max_score, min_score):
                return int(self.score)
            return self.score
        return None

    @property
    def formatted_progress(self):
        """Return the progress of the media in a formatted string."""
        return str(self.progress)

    def increase_progress(self):
        """Increase the progress of the media by one."""
        self.progress += 1
        self.save()
        logger.info("Incresed progress of %s to %s", self, self.progress)

    def decrease_progress(self):
        """Decrease the progress of the media by one."""
        self.progress -= 1
        self.save()
        logger.info("Decreased progress of %s to %s", self, self.progress)


class BasicMedia(Media):
    """Model for basic media types."""

    objects = MediaManager()


class TV(Media):
    """Model for TV shows."""

    class Commentary(models.TextChoices):
        """Which takes the show page lists under the show."""

        OFF = "", _("Off")
        SEASON = "season", _("Season commentary")
        EPISODE = "episode", _("Season and episode commentary")

    commentary_view = models.CharField(
        max_length=8, blank=True, default="", choices=Commentary
    )

    tracker = FieldTracker()
    show_parts = models.BooleanField(default=False)  # show per-part ratings

    class Meta:
        """Meta options for the model."""

        ordering = ["user", "item"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "item"],
                name="%(app_label)s_%(class)s_unique_item_user",
            ),
        ]

    @tracker  # postpone field reset until after the save
    def save(self, *args, **kwargs):
        """Save the media instance."""
        super(Media, self).save(*args, **kwargs)

        if self.tracker.has_changed("status"):
            if self.status == Status.COMPLETED.value:
                self._completed()

            elif self.status == Status.DROPPED.value:
                self._mark_in_progress_seasons_as_dropped()

            elif (
                self.status == Status.IN_PROGRESS.value
                and not self.seasons.filter(status=Status.IN_PROGRESS.value).exists()
            ):
                self._start_next_available_season()

            self.item.fetch_releases(delay=True)

    @property
    def progress(self):
        """Return the total episodes watched for the TV show."""
        return sum(
            season.progress
            for season in self.seasons.all()
            if season.item.season_number != 0
        )

    @property
    def last_watched(self):
        """Return the latest watched episode in SxxExx format."""
        watched_episodes = [
            {
                "season": season.item.season_number,
                "episode": episode.item.episode_number,
                "end_date": episode.end_date,
            }
            for season in self.seasons.all()
            if hasattr(season, "episodes") and season.item.season_number != 0
            for episode in season.episodes.all()
            if episode.end_date is not None
        ]

        if not watched_episodes:
            return ""

        latest_episode = max(
            watched_episodes,
            key=lambda x: (x["end_date"], x["season"], x["episode"]),
        )

        return f"S{latest_episode['season']:02d}E{latest_episode['episode']:02d}"

    @property
    def progressed_at(self):
        """Return the date when the last episode was watched."""
        dates = [
            season.progressed_at
            for season in self.seasons.all()
            if season.progressed_at and season.item.season_number != 0
        ]
        return max(dates) if dates else None

    @property
    def start_date(self):
        """Return the date of the first episode watched."""
        dates = [
            season.start_date
            for season in self.seasons.all()
            if season.start_date and season.item.season_number != 0
        ]
        return min(dates) if dates else None

    @property
    def end_date(self):
        """Return the date of the last episode watched."""
        dates = [
            season.end_date
            for season in self.seasons.all()
            if season.end_date and season.item.season_number != 0
        ]
        return max(dates) if dates else None

    def _completed(self):
        """Create remaining seasons and episodes for a TV show."""
        tv_metadata = providers.services.get_media_metadata(
            self.item.media_type,
            self.item.media_id,
            self.item.source,
        )
        max_progress = tv_metadata["max_progress"]

        if not max_progress or self.progress > max_progress:
            return

        seasons_to_create = []
        seasons_to_update = []
        episodes_to_create = []
        current_date = timezone.localdate()
        tv_completed = True

        season_numbers = [
            season["season_number"]
            for season in tv_metadata["related"]["seasons"]
            if season["season_number"] != 0
        ]
        tv_with_seasons_metadata = providers.services.get_media_metadata(
            "tv_with_seasons",
            self.item.media_id,
            self.item.source,
            season_numbers,
        )
        for season_number in season_numbers:
            season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]

            item, _created = Item.objects.get_or_create(
                media_id=self.item.media_id,
                source=self.item.source,
                media_type=MediaTypes.SEASON.value,
                season_number=season_number,
                defaults={
                    "title": self.item.title,
                    "image": season_metadata["image"],
                },
            )
            try:
                season_instance = Season.objects.get(
                    item=item,
                    user=self.user,
                )
                target_status = season_instance.get_completion_status(
                    season_metadata,
                    unreleased_only_status=Status.PLANNING.value,
                    current_date=current_date,
                )

                if season_instance.status != target_status:
                    season_instance.status = target_status
                    seasons_to_update.append(season_instance)

            except Season.DoesNotExist:
                season_instance = Season(
                    item=item,
                    score=None,
                    notes="",
                    related_tv=self,
                    user=self.user,
                )
                target_status = season_instance.get_completion_status(
                    season_metadata,
                    unreleased_only_status=Status.PLANNING.value,
                    current_date=current_date,
                )
                season_instance.status = target_status
                seasons_to_create.append(
                    season_instance,
                )

            if target_status != Status.COMPLETED.value:
                tv_completed = False

        bulk_create_with_history(seasons_to_create, Season)
        bulk_update_with_history(seasons_to_update, Season, ["status"])

        for season_instance in seasons_to_create + seasons_to_update:
            season_metadata = tv_with_seasons_metadata[
                f"season/{season_instance.item.season_number}"
            ]
            season_instance.watched_today = getattr(self, "watched_today", None)
            episodes_to_create.extend(
                season_instance.get_remaining_eps(
                    season_metadata,
                    current_date=current_date,
                ),
            )
        bulk_create_with_history(episodes_to_create, Episode)

        if episodes_to_create:
            self.create_user_message(
                ngettext_lazy(
                    "%(title)s had %(count)d released episode marked as watched "
                    "automatically.",
                    "%(title)s had %(count)d released episodes marked as watched "
                    "automatically.",
                    "count",
                ),
                level=UserMessageLevel.INFO,
                count=len(episodes_to_create),
            )

        if not tv_completed:
            self.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [self],
                TV,
                fields=["status"],
            )
            self.create_user_message(
                _(
                    "%(title)s was left in progress because unreleased episodes or "
                    "seasons remain.",
                ),
                level=UserMessageLevel.WARNING,
            )

    def _mark_in_progress_seasons_as_dropped(self):
        """Mark all in-progress seasons as dropped."""
        in_progress_seasons = list(
            self.seasons.filter(status=Status.IN_PROGRESS.value),
        )

        for season in in_progress_seasons:
            season.status = Status.DROPPED.value

        if in_progress_seasons:
            bulk_update_with_history(
                in_progress_seasons,
                Season,
                fields=["status"],
            )

    def _start_next_available_season(
        self,
        min_season_number=0,
    ):
        """Find the next available season to watch and set it to in-progress."""
        min_season_number = int(min_season_number or 0)
        current_date = timezone.localdate()
        existing_seasons = {
            season.item.season_number: season
            for season in self.seasons.filter(
                item__season_number__gt=min_season_number,
            ).order_by("item__season_number")
        }
        tv_metadata = providers.services.get_media_metadata(
            self.item.media_type,
            self.item.media_id,
            self.item.source,
        )
        related_seasons = tv_metadata.get("related", {}).get("seasons", [])

        season_started = False
        started_season_number = None

        for season_data in related_seasons:
            season_number = season_data["season_number"]
            if season_number <= min_season_number:
                continue

            next_unwatched_season = existing_seasons.get(season_number)
            if (
                next_unwatched_season
                and next_unwatched_season.status == Status.COMPLETED.value
            ):
                continue

            if not app.helpers.is_released_date(
                season_data.get("first_air_date"),
                current_date,
            ):
                continue

            if next_unwatched_season is None:
                item, _created = Item.objects.get_or_create(
                    media_id=self.item.media_id,
                    source=self.item.source,
                    media_type=MediaTypes.SEASON.value,
                    season_number=season_number,
                    defaults={
                        "title": self.item.title,
                        "image": season_data["image"],
                    },
                )

                next_unwatched_season = Season(
                    item=item,
                    user=self.user,
                    related_tv=self,
                    status=Status.IN_PROGRESS.value,
                )
                bulk_create_with_history([next_unwatched_season], Season)
                season_started = True
                started_season_number = season_number
                break

            if next_unwatched_season.status != Status.IN_PROGRESS.value:
                next_unwatched_season.status = Status.IN_PROGRESS.value
                bulk_update_with_history(
                    [next_unwatched_season],
                    Season,
                    fields=["status"],
                )
                season_started = True
                started_season_number = season_number
            else:
                season_started = True
            break

        if season_started and self.status != Status.IN_PROGRESS.value:
            self.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [self],
                TV,
                fields=["status"],
            )

        if started_season_number is not None:
            self.create_user_message(
                _(
                    "%(title)s Season %(season_number)s was marked as in progress "
                    "automatically.",
                ),
                level=UserMessageLevel.INFO,
                season_number=started_season_number,
            )

        return season_started

    def _handle_completed_season(
        self,
        completed_season_number,
    ):
        """Start the next season, or complete the TV show if no seasons remain."""
        if self._start_next_available_season(
            completed_season_number,
        ):
            return

        incomplete_seasons_exist = (
            self.seasons.filter(
                item__season_number__gt=0,
            )
            .exclude(
                status=Status.COMPLETED.value,
            )
            .exists()
        )

        if incomplete_seasons_exist and self.status != Status.IN_PROGRESS.value:
            self.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [self],
                TV,
                fields=["status"],
            )
            self.create_user_message(
                _(
                    "%(title)s remains in progress because another season is "
                    "still pending or has not aired yet.",
                ),
                level=UserMessageLevel.INFO,
            )

        elif not incomplete_seasons_exist and self.status != Status.COMPLETED.value:
            self.status = Status.COMPLETED.value
            bulk_update_with_history(
                [self],
                TV,
                fields=["status"],
            )
            self.create_user_message(
                _("%(title)s was marked as completed automatically."),
                level=UserMessageLevel.SUCCESS,
            )


class Season(Media):
    """Model for seasons of TV shows."""

    related_tv = models.ForeignKey(
        TV,
        on_delete=models.CASCADE,
        related_name="seasons",
    )
    show_parts = models.BooleanField(default=False)  # show per-part ratings

    tracker = FieldTracker()

    class Meta:
        """Limit the uniqueness of seasons.

        Only one season per media can have the same season number.
        """

        constraints = [
            models.UniqueConstraint(
                fields=["related_tv", "item"],
                name="%(app_label)s_season_unique_tv_item",
            ),
        ]

    def __str__(self):
        """Return the title of the media and season number."""
        return f"{self.item.title} S{self.item.season_number}"

    @tracker  # postpone field reset until after the save
    def save(self, *args, **kwargs):
        """Save the media instance."""
        # if related_tv is not set
        if self.related_tv_id is None:
            self.related_tv = self.get_tv()

        super(Media, self).save(*args, **kwargs)

        if self.tracker.has_changed("status"):
            if self.status == Status.COMPLETED.value:
                season_metadata = providers.services.get_media_metadata(
                    MediaTypes.SEASON.value,
                    self.item.media_id,
                    self.item.source,
                    [self.item.season_number],
                )
                current_date = timezone.localdate()
                target_status = self.get_completion_status(
                    season_metadata,
                    unreleased_only_status=Status.IN_PROGRESS.value,
                    current_date=current_date,
                )
                episodes_to_create = self.get_remaining_eps(
                    season_metadata,
                    current_date=current_date,
                )
                if episodes_to_create:
                    bulk_create_with_history(
                        episodes_to_create,
                        Episode,
                    )
                    self.create_user_message(
                        ngettext_lazy(
                            "%(title)s had %(count)d released episode marked as "
                            "watched automatically.",
                            "%(title)s had %(count)d released episodes marked as "
                            "watched automatically.",
                            "count",
                        ),
                        level=UserMessageLevel.INFO,
                        count=len(episodes_to_create),
                    )

                if target_status == Status.COMPLETED.value:
                    self.related_tv._handle_completed_season(
                        self.item.season_number,
                    )
                else:
                    self.status = target_status
                    bulk_update_with_history(
                        [self],
                        Season,
                        fields=["status"],
                    )
                    self.create_user_message(
                        _(
                            "%(title)s was left in progress because unreleased "
                            "episodes remain.",
                        ),
                        level=UserMessageLevel.WARNING,
                    )

                    if self.related_tv.status != Status.IN_PROGRESS.value:
                        self.related_tv.status = Status.IN_PROGRESS.value
                        bulk_update_with_history(
                            [self.related_tv],
                            TV,
                            fields=["status"],
                        )

            elif (
                self.status == Status.DROPPED.value
                and self.related_tv.status != Status.DROPPED.value
                and self.item.season_number != 0
            ):
                self.related_tv.status = Status.DROPPED.value
                bulk_update_with_history(
                    [self.related_tv],
                    TV,
                    fields=["status"],
                )

            elif (
                self.status == Status.IN_PROGRESS.value
                and self.related_tv.status != Status.IN_PROGRESS.value
            ):
                self.related_tv.status = Status.IN_PROGRESS.value
                bulk_update_with_history(
                    [self.related_tv],
                    TV,
                    fields=["status"],
                )

            self.item.fetch_releases(delay=True)

    def _get_latest_watched_episode_number(self):
        """Return the highest watched episode number for the season."""
        if self.pk is None:
            return 0

        latest_watched_ep_num = Episode.objects.filter(related_season=self).aggregate(
            latest_watched_ep_num=Max("item__episode_number"),
        )["latest_watched_ep_num"]

        return latest_watched_ep_num or 0

    def get_completion_status(
        self,
        season_metadata,
        unreleased_only_status,
        current_date,
    ):
        """Return the season status after completing all already released episodes."""
        latest_watched_ep_num = self._get_latest_watched_episode_number()
        released_remaining_exists = False
        unreleased_remaining_exists = False

        for episode in season_metadata["episodes"]:
            if episode["episode_number"] <= latest_watched_ep_num:
                continue

            if app.helpers.is_released_date(episode.get("air_date"), current_date):
                released_remaining_exists = True
            else:
                unreleased_remaining_exists = True

        if not unreleased_remaining_exists:
            return Status.COMPLETED.value

        if latest_watched_ep_num > 0 or released_remaining_exists:
            return Status.IN_PROGRESS.value

        return unreleased_only_status

    @property
    def progress(self):
        """Return the current episode number of the season."""
        episodes = self.episodes.all()
        if not episodes:
            return 0

        if self.status == Status.IN_PROGRESS.value:
            # Sort by most recently watched, then by episode number
            sorted_episodes = sorted(
                episodes,
                key=lambda e: (
                    e.end_date is not None,
                    e.end_date.timestamp() if e.end_date else 0,
                    e.item.episode_number,
                ),
                reverse=True,
            )
        else:
            # Default sorting by episode_number
            sorted_episodes = sorted(
                episodes,
                key=lambda e: -e.item.episode_number,
            )

        return sorted_episodes[0].item.episode_number

    @property
    def progressed_at(self):
        """Return the date when the last episode was watched."""
        dates = [
            episode.end_date
            for episode in self.episodes.all()
            if episode.end_date is not None
        ]
        return max(dates) if dates else None

    @property
    def start_date(self):
        """Return the date of the first episode watched."""
        dates = [
            episode.end_date
            for episode in self.episodes.all()
            if episode.end_date is not None
        ]
        return min(dates) if dates else None

    @property
    def end_date(self):
        """Return the date of the last episode watched."""
        dates = [
            episode.end_date
            for episode in self.episodes.all()
            if episode.end_date is not None
        ]
        return max(dates) if dates else None

    def increase_progress(self):
        """Watch the next episode of the season."""
        season_metadata = providers.services.get_media_metadata(
            MediaTypes.SEASON.value,
            self.item.media_id,
            self.item.source,
            [self.item.season_number],
        )
        episodes = season_metadata["episodes"]

        if self.progress == 0:
            # start watching from the first episode
            next_episode_number = episodes[0]["episode_number"]
        else:
            next_episode_number = providers.tmdb.find_next_episode(
                self.progress,
                episodes,
            )

        now = timezone.now().replace(second=0, microsecond=0)

        if next_episode_number:
            self.watch(next_episode_number, now)
        else:
            logger.info("No more episodes to watch.")

    def watch(self, episode_number, end_date, notes="", score=None):
        """Create or add a repeat to an episode of the season, and return it."""
        item = self.get_episode_item(episode_number)

        episode = Episode.objects.create(
            related_season=self,
            item=item,
            end_date=end_date,
            notes=notes,
            score=score,
        )
        logger.info(
            "%s created successfully.",
            episode,
        )
        return episode

    def decrease_progress(self):
        """Unwatch the current episode of the season."""
        self.unwatch(self.progress)

    def unwatch(self, episode_number):
        """Unwatch the episode instance."""
        item = self.get_episode_item(episode_number)

        episodes = Episode.objects.filter(
            related_season=self,
            item=item,
        ).order_by("-end_date")

        episode = episodes.first()

        if episode is None:
            logger.warning(
                "Episode %s does not exist.",
                self.item,
            )
            return

        # Get count before deletion for logging
        remaining_count = episodes.count() - 1

        episode.delete()
        if not remaining_count:
            from integrations.models import Removed  # noqa: PLC0415

            Removed.remember(self.user, item)
        logger.info(
            "Deleted %s S%02dE%02d (%d remaining instances)",
            self.item.title,
            self.item.season_number,
            episode_number,
            remaining_count,
        )

    def get_tv(self):
        """Get related TV instance for a season and create it if it doesn't exist."""
        try:
            tv = TV.objects.get(
                item__media_id=self.item.media_id,
                item__media_type=MediaTypes.TV.value,
                item__season_number=None,
                item__source=self.item.source,
                user=self.user,
            )
        except TV.DoesNotExist:
            tv_metadata = providers.services.get_media_metadata(
                MediaTypes.TV.value,
                self.item.media_id,
                self.item.source,
            )

            # creating tv with multiple seasons from a completed season
            if (
                self.status == Status.COMPLETED.value
                and tv_metadata["details"]["seasons"] > 1
            ):
                status = Status.IN_PROGRESS.value
            else:
                status = self.status

            item, _created = Item.objects.get_or_create(
                media_id=self.item.media_id,
                source=Sources.TMDB.value,
                media_type=MediaTypes.TV.value,
                defaults={
                    "title": tv_metadata["title"],
                    "image": tv_metadata["image"],
                },
            )

            tv = TV(
                item=item,
                score=None,
                status=status,
                notes="",
                user=self.user,
            )

            # save_base to avoid custom save method
            TV.save_base(tv)

            logger.info("%s did not exist, it was created successfully.", tv)

        return tv

    def get_remaining_eps(
        self,
        season_metadata,
        current_date,
    ):
        """Return episodes needed to complete a season."""
        latest_watched_ep_num = self._get_latest_watched_episode_number()
        episodes_to_create = []

        # Calculate current time once before the loop
        now = timezone.now().replace(second=0, microsecond=0)

        # Create Episode objects for the remaining episodes
        for episode in reversed(season_metadata["episodes"]):
            if episode["episode_number"] <= latest_watched_ep_num:
                break

            if not app.helpers.is_released_date(
                episode.get("air_date"),
                current_date,
            ):
                continue

            item = self.get_episode_item(episode["episode_number"], season_metadata)

            # Resolve end_date based on what the form said, else the preference
            end_date = self.user.resolve_watch_date(now, episode.get("air_date"))
            today = getattr(self, "watched_today", None)
            if today:
                end_date = now
            elif today is False and end_date == now:
                end_date = None

            episode_db = Episode(
                related_season=self,
                item=item,
                end_date=end_date,
            )
            episodes_to_create.append(episode_db)

        return episodes_to_create

    def get_episode_item(self, episode_number, season_metadata=None):
        """Get the episode item instance, create it if it doesn't exist."""
        if not season_metadata:
            season_metadata = providers.services.get_media_metadata(
                MediaTypes.SEASON.value,
                self.item.media_id,
                self.item.source,
                [self.item.season_number],
            )

        image = settings.IMG_NONE
        for episode in season_metadata["episodes"]:
            if episode["episode_number"] == int(episode_number):
                if episode.get("still_path"):
                    image = (
                        f"https://image.tmdb.org/t/p/original{episode['still_path']}"
                    )
                elif "image" in episode:
                    # for manual seasons
                    image = episode["image"]
                else:
                    image = settings.IMG_NONE
                break

        item, _created = Item.objects.get_or_create(
            media_id=self.item.media_id,
            source=self.item.source,
            media_type=MediaTypes.EPISODE.value,
            season_number=self.item.season_number,
            episode_number=episode_number,
            defaults={
                "title": self.item.title,
                "image": image,
            },
        )

        return item


class Episode(models.Model):
    """Model for episodes of a season."""

    history = HistoricalRecords(
        cascade_delete_history=True,
        excluded_fields=["item", "related_season", "created_at"],
    )

    created_at = models.DateTimeField(auto_now_add=True)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    related_season = models.ForeignKey(
        Season,
        on_delete=models.CASCADE,
        related_name="episodes",
    )
    end_date = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    score = models.DecimalField(
        null=True,
        blank=True,
        max_digits=3,
        decimal_places=1,
        validators=[MinValueValidator(0), MaxValueValidator(10)],
    )

    class Meta:
        """Meta options for the model."""

        ordering = [
            "related_season",
            "item__episode_number",
            "-end_date",
            "-created_at",
        ]

    def __str__(self):
        """Return the season and episode number."""
        return self.item.__str__()

    def save(self, *args, **kwargs):
        """Save the episode instance."""
        super().save(*args, **kwargs)

        season_number = self.item.season_number
        tv_with_seasons_metadata = providers.services.get_media_metadata(
            "tv_with_seasons",
            self.item.media_id,
            self.item.source,
            [season_number],
        )
        season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]
        max_progress = len(season_metadata["episodes"])

        # clear prefetch cache to get the updated episodes
        self.related_season.refresh_from_db()

        is_finale = self.item.episode_number == max_progress
        season_just_completed = False
        if is_finale:
            if self.related_season.status != Status.COMPLETED.value:
                self.related_season.status = Status.COMPLETED.value
                bulk_update_with_history(
                    [self.related_season],
                    Season,
                    fields=["status"],
                )
                season_just_completed = True
                self.related_season.create_user_message(
                    _("%(title)s was marked as completed automatically."),
                    level=UserMessageLevel.SUCCESS,
                )

        elif self.related_season.status != Status.IN_PROGRESS.value:
            self.related_season.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [self.related_season],
                Season,
                fields=["status"],
            )

        if season_just_completed:
            self.related_season.related_tv._handle_completed_season(season_number)
        elif (
            not is_finale
            and self.related_season.related_tv.status != Status.IN_PROGRESS.value
        ):
            self.related_season.related_tv.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [self.related_season.related_tv],
                TV,
                fields=["status"],
            )

    def delete(self, *args, **kwargs):
        """Delete the episode instance and update parent statuses if needed."""
        season = self.related_season
        tv = season.related_tv
        deleted_episode_number = self.item.episode_number

        super().delete(*args, **kwargs)

        self._update_parent_statuses_after_delete(season, tv, deleted_episode_number)

    def _update_parent_statuses_after_delete(self, season, tv, deleted_episode_number):
        """Move completed parents back to in progress after unwatching progress."""
        season.refresh_from_db()
        tv.refresh_from_db()

        if (
            season.status == Status.COMPLETED.value
            and season.progress < deleted_episode_number
        ):
            season.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [season],
                Season,
                fields=["status"],
                default_user=season.user,
            )

        if (
            season.status != Status.COMPLETED.value
            and tv.status == Status.COMPLETED.value
        ):
            tv.status = Status.IN_PROGRESS.value
            bulk_update_with_history(
                [tv],
                TV,
                fields=["status"],
                default_user=season.user,
            )


class Manga(Media):
    """Model for manga."""

    tracker = FieldTracker()


class Anime(Media):
    """Model for anime."""

    tracker = FieldTracker()
    show_parts = models.BooleanField(default=False)  # show per-part ratings


class Movie(Media):
    """Model for movies."""

    tracker = FieldTracker()


class Game(Media):
    """Model for games."""

    tracker = FieldTracker()
    # Hidden games stay on your list but never show on your public pages.
    hidden = models.BooleanField(default=False)

    @property
    def formatted_progress(self):
        """Return progress in hours:minutes format."""
        return app.helpers.minutes_to_hhmm(self.progress)

    def increase_progress(self):
        """Increase the progress of the media by 30 minutes."""
        self.progress += 30
        self._change_reason = "live"
        self.save()
        logger.info("Changed playtime of %s to %s", self, self.formatted_progress)

    def decrease_progress(self):
        """Decrease the progress of the media by 30 minutes."""
        self.progress -= 30
        self.save()
        logger.info("Changed playtime of %s to %s", self, self.formatted_progress)


class Book(Media):
    """Model for books."""

    tracker = FieldTracker()


class Comic(Media):
    """Model for comics."""

    tracker = FieldTracker()


class BoardGame(Media):
    """Model for board games."""

    tracker = FieldTracker()


class GameRecord(models.Model):
    """A free-form, editable block of data about one game: a playthrough, a review, ...

    `text` is Markdown. `fields` is an ordered list of [name, value] pairs the user
    edits freely (PC specs, OS settings, account stats, run facts).
    """

    class Kind(models.TextChoices):
        """What a record holds."""

        PLAYTHROUGH = "playthrough", _("Playthrough")
        REVIEW = "review", _("Comment or review")
        SYSTEM = "system", _("System data")
        ACCOUNT = "account", _("Account data")
        NOTE = "note", _("Note")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="records")
    kind = models.CharField(max_length=12, choices=Kind, default=Kind.NOTE)
    title = models.CharField(max_length=200, blank=True)
    text = models.TextField(blank=True)
    fields = models.JSONField(default=list, blank=True)
    happened_on = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Newest first."""

        ordering = ["-happened_on", "-updated_at"]
        indexes = [models.Index(fields=["user", "item", "kind"])]

    def __str__(self):
        """Return the kind and title."""
        return f"{self.kind}: {self.title or self.item}"


class Attachment(models.Model):
    """A quote or screenshot kept on a title; content_type is set for images."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="+")
    text = models.TextField(blank=True, default="")
    # ponytail: in the database so backups carry it; files on disk if it grows large
    image = models.BinaryField(null=True, blank=True)
    content_type = models.CharField(max_length=20, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Oldest first, as added."""

        ordering = ["created_at", "pk"]

    def __str__(self):
        """Return the text or the item."""
        return self.text[:50] or str(self.item)


class AnimeLink(models.Model):
    """One anime entry placed under another: as a season or as a special episode."""

    class Kind(models.TextChoices):
        """How the child belongs to the parent."""

        SEASON = "season", _("Season")
        MOVIE = "movie", _("Movie")
        SPECIAL = "special", _("Special episode (S00)")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    child = models.ForeignKey(
        Item, on_delete=models.CASCADE, related_name="anime_parent_links"
    )
    parent = models.ForeignKey(
        Item, on_delete=models.CASCADE, related_name="anime_child_links"
    )
    kind = models.CharField(max_length=8, choices=Kind, default=Kind.SEASON)
    number = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        """One parent per entry and user, ordered by number."""

        ordering = ["kind", "number", "child__title"]  # movie, season, special
        constraints = [
            models.UniqueConstraint(
                fields=["user", "child"], name="anime_link_one_parent"
            ),
        ]

    def __str__(self):
        """Return child, kind and parent."""
        return f"{self.child} is {self.kind} of {self.parent}"


class AnimeEpisode(models.Model):
    """Your rating and comment on one episode of an anime entry."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    number = models.PositiveIntegerField()
    score = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    notes = models.TextField(blank=True, default="")

    class Meta:
        """One record per episode and user."""

        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "item", "number"], name="app_animeepisode_one"
            )
        ]

    def __str__(self):
        """Name the episode."""
        return f"{self.item} E{self.number}"


class TitleNote(models.Model):
    """Your pace tag and content warnings for one title."""

    PACES = (("slow", _("Slow")), ("medium", _("Medium")), ("fast", _("Fast")))

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="+")
    pace = models.CharField(max_length=6, blank=True, default="", choices=PACES)
    warnings = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        """One note per user and title."""

        constraints = [
            UniqueConstraint(fields=["user", "item"], name="title_note_unique"),
        ]

    def __str__(self):
        """Return pace and warnings."""
        return f"{self.pace} {self.warnings}".strip()


class ViewPrefs(models.Model):
    """Display choices that are off until you turn them on."""

    LANGUAGES = (("", _("As tracked")), ("en", "English"), ("original", _("Original")))

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="view_prefs"
    )
    content_warnings = models.BooleanField(default=False)
    title_language = models.CharField(
        max_length=8, blank=True, default="", choices=LANGUAGES
    )

    def __str__(self):
        """Return the owner."""
        return str(self.user)
