from http import HTTPStatus as HTTP  # noqa: N814

from django.utils import timezone
from django.utils.timezone import localdate
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
)
from rest_framework import views as drf_views
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.examples import (
    CONSUMPTION_EXAMPLE,
    EPISODE_DETAILS_EXAMPLE,
    METADATA_SYNCED_EXAMPLE,
    TRACKED_EPISODE_EXAMPLE,
)
from api.exceptions import ApiError
from api.helpers import (
    fetch_episode_metadata,
    get_form_errors,
    get_item_lists,
    get_user_season,
    require_update_fields,
    save_update,
    validate_media_path,
    validate_update,
)
from api.schemas import (
    EPISODE_PATH_PARAMS,
    BadGatewayResponse,
    BadRequestResponse,
    EpisodeNumberParam,
    MediaIdParam,
    MediaTypeParam,
    NotFoundResponse,
    SeasonNumberParam,
    SourceCompleteParam,
    TooManyRequestsResponse,
)
from api.serializers import (
    ApiMessageResponseSerializer,
    CompleteEpisodeSerializer,
    EpisodeSerializer,
    HistorySerializer,
    UpdateEpisodeSerializer,
    WatchEpisodeSerializer,
)
from app.forms import get_form_class
from app.models import BasicMedia, Episode, Item, MediaTypes, Season
from app.providers import services

from .scoped import (
    EPISODE,
    ChangesHistoryView,
    ConsumptionEntryDetailView,
    ConsumptionHistoryView,
    ItemListDetailView,
    ItemListsView,
)
from .seasons import MediaSeasonSyncView


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/
class MediaEpisodeDetailView(drf_views.APIView):
    """Episode view."""

    serializer_class = CompleteEpisodeSerializer

    @extend_schema(
        operation_id="episode_detail_delete",
        summary="Delete episode",
        parameters=[*EPISODE_PATH_PARAMS],
        responses={
            204: OpenApiResponse(description="Media item deleted successfully"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def delete(
        self,
        request,
        media_type,
        source,
        media_id,
        season_number,
        episode_number,
    ):
        """Delete a tracked episode item for the authenticated user."""
        user = request.user

        validate_media_path(media_type, source, child_type=MediaTypes.EPISODE.value)

        user_medias = BasicMedia.objects.filter_media(
            user,
            media_id,
            MediaTypes.EPISODE.value,
            source,
            season_number=season_number,
            episode_number=episode_number,
        )

        if not user_medias:
            msg = "Episode not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        for media in user_medias:
            media.delete()

        return Response(
            status=HTTP.NO_CONTENT,
        )

    @extend_schema(
        operation_id="episode_detail_get",
        summary="Get episode details",
        parameters=[*EPISODE_PATH_PARAMS],
        responses={
            200: OpenApiResponse(
                CompleteEpisodeSerializer,
                description="Successful response",
                examples=[EPISODE_DETAILS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, request, media_type, source, media_id, season_number, episode_number):
        """Retrieve details of a specific episode for the authenticated user."""
        validate_media_path(media_type, source, child_type=MediaTypes.EPISODE.value)

        media_metadata, episode = fetch_episode_metadata(
            media_id,
            source,
            season_number,
            episode_number,
        )

        detail = self.get_detail(
            request.user,
            source,
            media_id,
            season_number,
            media_metadata,
            episode,
        )
        return Response(detail, status=HTTP.OK)

    @extend_schema(
        operation_id="episode_detail_patch",
        summary="Update episode",
        parameters=[*EPISODE_PATH_PARAMS],
        request=UpdateEpisodeSerializer,
        responses={
            200: OpenApiResponse(
                CompleteEpisodeSerializer,
                description="Successful response",
                examples=[EPISODE_DETAILS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def patch(
        self,
        request,
        media_type,
        source,
        media_id,
        season_number,
        episode_number,
    ):
        """Update a tracked episode item."""
        user = request.user

        validate_media_path(media_type, source, child_type=MediaTypes.EPISODE.value)

        user_medias = BasicMedia.objects.filter_media(
            user,
            media_id,
            MediaTypes.EPISODE.value,
            source,
            season_number=season_number,
            episode_number=episode_number,
        )

        if not user_medias:
            msg = "Episode not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        media = user_medias[0]

        serializer = UpdateEpisodeSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        require_update_fields(data)
        form = validate_update(media, data)

        # Fetched before saving, so that nothing is saved if the provider fails
        media_metadata, episode = fetch_episode_metadata(
            media_id,
            source,
            season_number,
            episode_number,
        )
        save_update(form, HTTP.BAD_REQUEST.phrase)

        detail = self.get_detail(
            user,
            source,
            media_id,
            season_number,
            media_metadata,
            episode,
        )
        return Response(detail, status=HTTP.OK)

    @staticmethod
    def get_detail(
        user,
        source,
        media_id,
        season_number,
        media_metadata,
        episode,
    ):
        """Return the provider metadata of an episode with the user's tracking data.

        `media_metadata` is the metadata of the season of the episode, and
        `episode` the metadata of the episode in it.
        """
        episode_number = episode["episode_number"]
        user_medias = BasicMedia.objects.filter_media_prefetch(
            user,
            media_id,
            MediaTypes.EPISODE.value,
            source,
            season_number=season_number,
            episode_number=episode_number,
        )
        media_metadata.pop("episodes", None)

        lists = get_item_lists(
            user,
            media_id,
            source,
            MediaTypes.EPISODE.value,
            season_number=season_number,
            episode_number=episode_number,
        )

        return CompleteEpisodeSerializer(
            {
                "media_metadata": media_metadata,
                "episode": episode,
                "user_medias": user_medias,
                "lists": lists,
            },
        ).data

    @extend_schema(
        operation_id="media_episode_detail_post",
        summary="Track an episode",
        parameters=[
            MediaTypeParam,
            SourceCompleteParam,
            MediaIdParam,
            SeasonNumberParam,
            EpisodeNumberParam,
        ],
        request=UpdateEpisodeSerializer,
        responses={
            201: OpenApiResponse(
                EpisodeSerializer,
                description="Episode tracked successfully",
                examples=[TRACKED_EPISODE_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(
        self, request, media_type, source, media_id, season_number, episode_number
    ):
        """Track an episode of a tv serie for the authenticated user."""
        user = request.user

        validate_media_path(
            media_type,
            source,
            child_type=MediaTypes.EPISODE.value,
        )

        # The episode can be tracked only if the user is tracking its season
        season_model = Season
        parent_season = season_model.objects.filter(
            item__media_id=media_id,
            item__source=source,
            item__media_type=MediaTypes.SEASON.value,
            item__season_number=season_number,
            user=user,
        ).first()
        if parent_season is None:
            msg = "Parent season is not tracked yet."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        serializer = UpdateEpisodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        # default watch date when tracking a new episode will be today
        data.setdefault("end_date", localdate())

        metadata = services.get_media_metadata(
            "episode",
            media_id,
            source,
            [season_number],
            episode_number,
        )

        item, _ = Item.objects.get_or_create(
            media_id=media_id,
            source=source,
            media_type=MediaTypes.EPISODE.value,
            season_number=season_number,
            episode_number=episode_number,
            defaults={
                "title": metadata.get("title"),
                "image": metadata.get("image"),
            },
        )

        episode_model = Episode
        instance = episode_model(item=item, related_season=parent_season)
        media_form = get_form_class(MediaTypes.EPISODE.value)(data, instance=instance)
        if not media_form.is_valid():
            raise ValidationError(get_form_errors(media_form))

        # Episodes can be watched more than once, so there is no conflict to handle
        media_form.save()

        serialized_data = EpisodeSerializer(media_form.instance).data
        return Response(serialized_data, status=HTTP.CREATED)


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/changes_history/  # noqa: E501, W505
class MediaEpisodeChangesHistoryView(ChangesHistoryView, scope=EPISODE):
    """Changes history episode view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/history/  # noqa: E501, W505
class MediaEpisodeConsumptionHistoryView(ConsumptionHistoryView, scope=EPISODE):
    """Episode consumption history view."""

    @extend_schema(
        operation_id="episode_consumption_history_post",
        summary="Add an episode consumption history entry",
        description=(
            "Records a new, distinct watch of the episode. Calling it again adds "
            "another entry (re-watch) instead of updating the existing one. "
            "The parent season must already be tracked, otherwise 404."
        ),
        parameters=EPISODE_PATH_PARAMS,
        request=WatchEpisodeSerializer,
        responses={
            201: OpenApiResponse(
                HistorySerializer,
                description="Consumption added successfully",
                examples=[CONSUMPTION_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(
        self,
        request,
        media_type,
        source,
        media_id,
        season_number,
        episode_number,
    ):
        """Add a new watch entry for an episode."""
        validate_media_path(
            media_type,
            source,
            child_type=MediaTypes.EPISODE.value,
        )

        serializer = WatchEpisodeSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        season = get_user_season(request.user, media_id, source, season_number)
        fetch_episode_metadata(media_id, source, season_number, episode_number)

        episode = season.watch(
            episode_number,
            data.get("end_date", timezone.now()),
            data.get("notes") or "",
        )
        return Response(HistorySerializer(episode).data, status=HTTP.CREATED)


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/history/[consumption_id]/  # noqa: E501, W505
class MediaEpisodeConsumptionEntryDetailView(ConsumptionEntryDetailView, scope=EPISODE):
    """Episode consumption history entry detail view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/lists/
class MediaEpisodeListsView(ItemListsView, scope=EPISODE):
    """Episode lists view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/lists/[list_id]/  # noqa: E501, W505
class MediaEpisodeListDetailView(ItemListDetailView, scope=EPISODE):
    """Episode list detail view."""


# /api/v1/media/[media_type]/[source]/[media_id]/[season_number]/[episode_number]/sync/
class MediaEpisodeSyncView(drf_views.APIView):
    """Sync episode view."""

    serializer_class = ApiMessageResponseSerializer

    @extend_schema(
        operation_id="episode_sync_post",
        summary="Sync episode metadata",
        parameters=[*EPISODE_PATH_PARAMS],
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
    def post(
        self,
        request,
        media_type,
        source,
        media_id,
        season_number,
        episode_number,  # noqa: ARG002
    ):
        """Redirect episode sync to season sync."""
        validate_media_path(
            media_type,
            source,
            child_type=MediaTypes.EPISODE.value,
            sync=True,
        )
        season_sync = MediaSeasonSyncView()
        return season_sync.post(
            request,
            media_type=media_type,
            source=source,
            media_id=media_id,
            season_number=season_number,
        )
