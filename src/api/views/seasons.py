from http import HTTPStatus as HTTP  # noqa: N814

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
)
from rest_framework import views as drf_views
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.examples import (
    CONSUMPTION_EXAMPLE,
    METADATA_SYNCED_EXAMPLE,
    SEASON_DETAILS_EXAMPLE,
    SEASON_EPISODES_EXAMPLE,
    TRACKED_SEASON_EXAMPLE,
)
from api.exceptions import ApiError
from api.helpers import (
    get_form_errors,
    get_item_lists,
    get_lists_by_number,
    get_user_season,
    paginate_data,
    parse_limit_offset,
    require_update_fields,
    save_update,
    sync_item_metadata,
    validate_media_path,
    validate_update,
)
from api.schemas import (
    PAGINATION_PARAMS,
    SEASON_PATH_PARAMS,
    BadGatewayResponse,
    BadRequestResponse,
    ConflictResponse,
    MediaIdParam,
    MediaTypeParam,
    NotFoundResponse,
    SeasonNumberParam,
    SourceCompleteParam,
    TooManyRequestsResponse,
)
from api.serializers import (
    ApiMessageResponseSerializer,
    CompleteMediaSerializer,
    EpisodeSerializer,
    HistorySerializer,
    MediaSerializer,
    PaginatedEpisodesSerializer,
    UpdateSeasonSerializer,
    WatchSeasonSerializer,
)
from app import details, tracking
from app.forms import get_form_class
from app.models import TV, BasicMedia, MediaTypes, Season
from app.providers import services
from users.models import MediaStatusChoices

from .scoped import (
    SEASON,
    ChangesHistoryView,
    ConsumptionEntryDetailView,
    ConsumptionHistoryView,
    ItemListDetailView,
    ItemListsView,
)


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/
class MediaSeasonDetailView(drf_views.APIView):
    """Season view."""

    serializer_class = CompleteMediaSerializer

    @extend_schema(
        operation_id="season_detail_delete",
        summary="Delete season",
        parameters=[*SEASON_PATH_PARAMS],
        responses={
            204: OpenApiResponse(description="Media item deleted successfully"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def delete(self, request, media_type, source, media_id, season_number):
        """Delete a tracked season item for the authenticated user."""
        user = request.user

        validate_media_path(media_type, source, child_type=MediaTypes.SEASON.value)

        user_medias = BasicMedia.objects.filter_media(
            user,
            media_id,
            MediaTypes.SEASON.value,
            source,
            season_number=season_number,
        )

        if not user_medias:
            msg = "Season not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        for media in user_medias:
            media.delete()

        return Response(
            status=HTTP.NO_CONTENT,
        )

    @extend_schema(
        operation_id="season_detail_get",
        summary="Get season details",
        parameters=[*SEASON_PATH_PARAMS],
        responses={
            200: OpenApiResponse(
                CompleteMediaSerializer,
                description="Successful response",
                examples=[SEASON_DETAILS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, request, media_type, source, media_id, season_number):
        """Retrieve details of a specific season for the authenticated user."""
        validate_media_path(media_type, source, child_type=MediaTypes.SEASON.value)

        media_metadata = services.get_media_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            [season_number],
        )
        if not media_metadata:
            msg = "Season not found."
            raise ApiError(msg, HTTP.NOT_FOUND)

        detail = self.get_detail(
            request.user,
            source,
            media_id,
            season_number,
            media_metadata,
        )
        return Response(detail, status=HTTP.OK)

    @extend_schema(
        operation_id="season_detail_patch",
        summary="Update season",
        parameters=[*SEASON_PATH_PARAMS],
        request=UpdateSeasonSerializer,
        responses={
            200: OpenApiResponse(
                CompleteMediaSerializer,
                description="Successful response",
                examples=[SEASON_DETAILS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def patch(self, request, media_type, source, media_id, season_number):
        """Update a tracked season item."""
        user = request.user

        validate_media_path(media_type, source, child_type=MediaTypes.SEASON.value)

        user_medias = BasicMedia.objects.filter_media(
            user,
            media_id,
            MediaTypes.SEASON.value,
            source,
            season_number=season_number,
        )

        if not user_medias:
            msg = "Season not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        media = user_medias[0]

        serializer = UpdateSeasonSerializer(
            data=request.data,
            instance=media,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        require_update_fields(data)
        form = validate_update(media, data)

        # Fetched before saving, so that nothing is saved if the provider fails
        media_metadata = services.get_media_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            [season_number],
        )
        save_update(form, "Failed to update season.")

        detail = self.get_detail(user, source, media_id, season_number, media_metadata)
        return Response(detail, status=HTTP.OK)

    @staticmethod
    def get_detail(user, source, media_id, season_number, media_metadata):
        """Return the provider metadata of a season with the user's tracking data.

        The tracking data are the user's consumptions and lists of the season and
        of its episodes.
        """
        user_medias = details.get_user_medias(
            user,
            media_metadata,
            MediaTypes.SEASON.value,
            media_id,
            source,
            season_number=season_number,
        )

        # Each episode shows its latest watch
        episodes_by_number = {
            number: watches[0]
            for number, watches in details.get_tracked_episodes(
                user,
                media_id,
                source,
                season_number,
            ).items()
        }
        episode_lists_by_number = BasicMedia.objects.get_season_episode_lists_by_number(
            user,
            episodes_by_number.values(),
        )
        for number, episode in episodes_by_number.items():
            episode.lists = episode_lists_by_number.get(number, [])

        lists = get_item_lists(
            user,
            media_id,
            source,
            MediaTypes.SEASON.value,
            season_number=season_number,
        )

        return CompleteMediaSerializer(
            {
                "media_metadata": media_metadata,
                "user_medias": user_medias,
                "episodes": episodes_by_number,
                "lists": lists,
            },
        ).data

    @extend_schema(
        operation_id="media_season_detail_post",
        summary="Track a season",
        parameters=[
            MediaTypeParam,
            SourceCompleteParam,
            MediaIdParam,
            SeasonNumberParam,
        ],
        request=UpdateSeasonSerializer,
        responses={
            201: OpenApiResponse(
                MediaSerializer,
                description="Season tracked successfully",
                examples=[TRACKED_SEASON_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            409: ConflictResponse,
        },
    )
    def post(self, request, media_type, source, media_id, season_number):
        """Track a season of a tv serie for the authenticated user."""
        user = request.user

        validate_media_path(
            media_type,
            source,
            child_type=MediaTypes.SEASON.value,
        )

        # The season can be tracked only if the user is tracking its tv serie
        parent_tv = TV.objects.filter(
            item__media_id=media_id,
            item__source=source,
            item__media_type=MediaTypes.TV.value,
            user=user,
        ).first()
        if parent_tv is None:
            msg = "Parent tv serie is not tracked yet."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        if Season.objects.filter(
            user=user,
            item__media_id=media_id,
            item__source=source,
            item__season_number=season_number,
            item__episode_number=None,
        ).exists():
            msg = "Conflict. Season is already tracked."
            raise ApiError(msg, HTTP.CONFLICT)

        serializer = UpdateSeasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        # default status when tracking a new season will be "planning"
        data["status"] = data.get("status") or MediaStatusChoices.PLANNING

        # Validate the fields before fetching the season from the provider
        form = get_form_class(MediaTypes.SEASON.value)(
            {
                **data,
                "media_type": MediaTypes.SEASON.value,
                "source": source,
                "media_id": media_id,
            },
        )
        if not form.is_valid():
            raise ValidationError(get_form_errors(form))

        try:
            media = tracking.track_media(
                user,
                MediaTypes.SEASON.value,
                media_id,
                source,
                data,
                season_number,
            )
        except tracking.InvalidFormError as error:
            raise ValidationError(get_form_errors(error.form)) from None
        except tracking.AlreadyTrackedError:
            msg = "Conflict. Season is already tracked."
            raise ApiError(msg, HTTP.CONFLICT) from None

        return Response(MediaSerializer(media).data, status=HTTP.CREATED)


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/changes_history/
class MediaSeasonChangesHistoryView(ChangesHistoryView, scope=SEASON):
    """Changes history season view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/episodes/
class MediaSeasonEpisodesView(drf_views.APIView):
    """Season episodes view."""

    serializer_class = PaginatedEpisodesSerializer

    @extend_schema(
        operation_id="season_episodes_get",
        summary="Get season episodes",
        parameters=[*SEASON_PATH_PARAMS, *PAGINATION_PARAMS],
        responses={
            200: OpenApiResponse(
                PaginatedEpisodesSerializer,
                description="Successful response",
                examples=[SEASON_EPISODES_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, request, media_type, source, media_id, season_number):
        """Retrieve the episodes for a specific season of a tv serie."""
        user = request.user
        limit, offset = parse_limit_offset(request)

        validate_media_path(media_type, source, child_type=MediaTypes.SEASON.value)

        media_metadata = services.get_media_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            [season_number],
        )

        episodes = []
        if "episodes" in media_metadata and media_metadata["episodes"] is not None:
            episodes = media_metadata["episodes"]

        paginated = paginate_data(request, episodes, limit, offset)

        episode_numbers = [
            episode.get("episode_number")
            for episode in paginated["results"]
            if episode.get("episode_number") is not None
        ]
        lists_by_number = get_lists_by_number(
            user,
            media_id,
            source,
            episode_numbers,
            season_number=season_number,
        )

        # Each episode shows its latest watch
        tracked_by_number = {
            number: watches[0]
            for number, watches in details.get_tracked_episodes(
                user,
                media_id,
                source,
                season_number,
                episode_numbers,
            ).items()
        }

        paginated["results"] = EpisodeSerializer(
            paginated["results"],
            many=True,
            context={
                "source": source,
                "tracked_episodes": tracked_by_number,
                "lists_by_number": lists_by_number,
            },
        ).data
        return Response(paginated, status=HTTP.OK)


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/history/
class MediaSeasonConsumptionHistoryView(ConsumptionHistoryView, scope=SEASON):
    """Season consumption history view."""

    @staticmethod
    def _resolve_episode_numbers(media_metadata, requested):
        """Return the sorted episode numbers of a season watch.

        Raise a 404 ApiError if the season or a requested episode doesn't exist.
        """
        available = [
            ep["episode_number"] for ep in (media_metadata or {}).get("episodes") or []
        ]
        if not available:
            msg = "Season not found."
            raise ApiError(msg, HTTP.NOT_FOUND)

        episode_numbers = requested or available
        unknown = sorted(set(episode_numbers) - set(available))
        if unknown:
            msg = f"Episodes not found: {unknown}."
            raise ApiError(msg, HTTP.NOT_FOUND)
        return sorted(set(episode_numbers))

    @extend_schema(
        operation_id="season_consumption_history_post",
        summary="Add season consumption history entries",
        description=(
            "Records a new watch entry for every episode of the season (or only "
            "for `episode_numbers` when given). Calling it again adds another "
            "entry per episode (re-watch). The season must already be tracked, "
            "otherwise 404."
        ),
        parameters=SEASON_PATH_PARAMS,
        request=WatchSeasonSerializer,
        responses={
            201: OpenApiResponse(
                HistorySerializer(many=True),
                description="Consumptions added successfully",
                examples=[CONSUMPTION_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(self, request, media_type, source, media_id, season_number):
        """Add a new watch entry for each episode of a season."""
        validate_media_path(
            media_type,
            source,
            child_type=MediaTypes.SEASON.value,
        )

        serializer = WatchSeasonSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        season = get_user_season(request.user, media_id, source, season_number)

        media_metadata = services.get_media_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            [season_number],
        )
        episode_numbers = self._resolve_episode_numbers(
            media_metadata,
            data.get("episode_numbers"),
        )

        end_date = data.get("end_date", timezone.now())
        notes = data.get("notes") or ""
        # If a watch fails, everything is rolled back
        with transaction.atomic():
            episodes = [
                season.watch(number, end_date, notes) for number in episode_numbers
            ]

        return Response(
            HistorySerializer(episodes, many=True).data,
            status=HTTP.CREATED,
        )


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/history/[consumption_id]/  # noqa: E501, W505
class MediaSeasonConsumptionEntryDetailView(ConsumptionEntryDetailView, scope=SEASON):
    """Season consumption history entry detail view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/lists/
class MediaSeasonListsView(ItemListsView, scope=SEASON):
    """Season lists view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/lists/[list_id]/
class MediaSeasonListDetailView(ItemListDetailView, scope=SEASON):
    """Season list detail view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/sync/
class MediaSeasonSyncView(drf_views.APIView):
    """Sync season."""

    serializer_class = ApiMessageResponseSerializer

    @extend_schema(
        operation_id="season_sync_post",
        summary="Sync season metadata",
        parameters=[*SEASON_PATH_PARAMS],
        request=None,
        responses={
            200: OpenApiResponse(
                ApiMessageResponseSerializer,
                description="Metadata synced",
                examples=[METADATA_SYNCED_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
            429: TooManyRequestsResponse,
        },
    )
    def post(self, _, media_type, source, media_id, season_number):
        """Trigger sync of metadata from provider (non-manual sources only)."""
        validate_media_path(
            media_type,
            source,
            child_type=MediaTypes.SEASON.value,
            sync=True,
        )

        sync_item_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            season_number,
        )
        return Response(
            {"detail": "Metadata synced successfully."},
            status=HTTP.OK,
        )
