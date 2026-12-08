from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
)
from rest_framework import views as drf_views
from rest_framework.response import Response

from api.examples import (
    METADATA_SYNCED_EXAMPLE,
    SEASON_DETAILS_EXAMPLE,
    SEASON_EPISODES_EXAMPLE,
)
from api.exceptions import ApiError
from api.helpers import (
    check_sync_rate_limit,
    get_item_lists,
    get_lists_by_number,
    paginate_data,
    parse_limit_offset,
    require_update_fields,
    save_validated_fields,
    validate_media_path,
)
from api.schemas import (
    PAGINATION_PARAMS,
    SEASON_PATH_PARAMS,
    BadGatewayResponse,
    BadRequestResponse,
    NotFoundResponse,
    TooManyRequestsResponse,
)
from api.serializers import (
    ApiMessageResponseSerializer,
    CompleteMediaSerializer,
    EpisodeSerializer,
    PaginatedEpisodesSerializer,
    UpdateSeasonSerializer,
)
from app.models import BasicMedia, Item, MediaTypes
from app.providers import services, tmdb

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

        # Fetched before saving, so that nothing is saved if the provider fails
        media_metadata = services.get_media_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            [season_number],
        )
        save_validated_fields(media, data, "Failed to update season.")

        detail = self.get_detail(user, source, media_id, season_number, media_metadata)
        return Response(detail, status=HTTP.OK)

    @staticmethod
    def get_detail(user, source, media_id, season_number, media_metadata):
        """Return the provider metadata of a season with the user's tracking data.

        The tracking data are the user's consumptions and lists of the season and
        of its episodes.
        """
        user_medias = BasicMedia.objects.filter_media_prefetch(
            user,
            media_id,
            MediaTypes.SEASON.value,
            source,
            season_number=season_number,
        )

        season_episodes = list(
            BasicMedia.objects.get_season_episodes(
                user,
                media_id,
                source,
                season_number=season_number,
            ),
        )
        episode_lists_by_number = BasicMedia.objects.get_season_episode_lists_by_number(
            user,
            season_episodes,
        )
        for tracked in season_episodes:
            episode_number = getattr(tracked.item, "episode_number", None)
            if episode_number is not None:
                tracked.lists = episode_lists_by_number.get(episode_number, [])

        episodes_by_number = {
            tracked.item.episode_number: tracked
            for tracked in season_episodes
            if getattr(tracked, "item", None) is not None
            and tracked.item.episode_number is not None
        }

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

        tracked_by_number = {}
        if episode_numbers:
            tracked_episodes = BasicMedia.objects.get_season_episodes(
                user,
                media_id,
                source,
                season_number=season_number,
                episode_numbers=episode_numbers,
            )
            for tracked in tracked_episodes:
                item = getattr(tracked, "item", None)
                tracked_number = getattr(item, "episode_number", None)
                if (
                    tracked_number is not None
                    and tracked_number in episode_numbers
                    and tracked_number not in tracked_by_number
                ):
                    tracked_by_number[tracked_number] = tracked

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
            202: OpenApiResponse(
                ApiMessageResponseSerializer,
                description="Accepted",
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

        cache_key = f"{source}_season_{media_id}_{season_number}"
        check_sync_rate_limit(cache_key)

        metadata = services.get_media_metadata(
            MediaTypes.SEASON.value,
            media_id,
            source,
            [season_number],
        )

        item, _ = Item.objects.update_or_create(
            media_id=media_id,
            source=source,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
            defaults={
                "title": metadata["title"],
                "image": metadata["image"],
            },
        )

        metadata["episodes"] = tmdb.process_episodes(
            metadata,
            [],
        )
        existing_episodes = {
            ep.episode_number: ep
            for ep in Item.objects.filter(
                source=source,
                media_type=MediaTypes.EPISODE.value,
                media_id=media_id,
                season_number=season_number,
            )
        }

        episodes_to_update = []

        for episode_data in metadata["episodes"]:
            episode_number = episode_data["episode_number"]
            if episode_number in existing_episodes:
                episode_item = existing_episodes[episode_number]
                episode_item.title = metadata["title"]
                episode_item.image = episode_data["image"]
                episodes_to_update.append(episode_item)

        if episodes_to_update:
            Item.objects.bulk_update(
                episodes_to_update,
                ["title", "image"],
                batch_size=100,
            )

        item.fetch_releases(delay=False)

        return Response(
            {"detail": "Metadata synced successfully."},
            status=HTTP.ACCEPTED,
        )
