from http import HTTPStatus as HTTP  # noqa: N814

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    PolymorphicProxySerializer,
    extend_schema,
)
from rest_framework import views as drf_views
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.changes_history_processor import (
    delete_changes_history_entry,
    get_changes_history_entry,
)
from api.examples import (
    CHANGES_HISTORY_RECORD_EXAMPLE,
    CONSUMPTION_EXAMPLE,
    MEDIA_DETAILS_EXAMPLE,
    MEDIA_LIST_EXAMPLE,
    METADATA_SYNCED_EXAMPLE,
    RECOMMENDATIONS_EXAMPLE,
    SEASONS_EXAMPLE,
    TRACKED_MEDIA_EXAMPLE,
)
from api.exceptions import ApiError
from api.helpers import (
    InvalidSortError,
    build_lists_by_item_id,
    fetch_episode_metadata,
    fetch_results_all_types,
    fetch_results_for_type,
    get_form_errors,
    get_item_lists,
    get_lists_by_number,
    paginate_data,
    parse_excluded_items,
    parse_limit_offset,
    parse_sort_filter,
    parse_status_param,
    require_update_fields,
    save_update,
    sync_item_metadata,
    validate_media_path,
    validate_update,
)
from api.schemas import (
    MEDIA_PATH_PARAMS,
    PAGINATION_PARAMS,
    BadGatewayResponse,
    BadRequestResponse,
    ConflictResponse,
    MediaSearchParam,
    MediaSortParam,
    MediaStatusFilterParam,
    MediaTypeCompleteParam,
    MediaTypeCompleteQueryParam,
    NotFoundResponse,
    TooManyRequestsResponse,
    history_id_param,
)
from api.serializers import (
    UPDATE_MEDIA_SERIALIZERS,
    ApiMessageResponseSerializer,
    ChangesHistoryEntrySerializer,
    CompleteMediaSerializer,
    HistorySerializer,
    MediaSerializer,
    MixedMediaSerializer,
    PaginatedMediaSerializer,
    RelatedResponseSerializer,
    TrackMediaSerializer,
    WatchMediaSerializer,
)
from app import details, tracking
from app.forms import EpisodeForm
from app.models import BasicMedia, Item, MediaTypes, Sources
from app.providers import services
from users.models import MediaStatusChoices

from .scoped import (
    MEDIA,
    ChangesHistoryView,
    ConsumptionEntryDetailView,
    ConsumptionHistoryView,
    ItemListDetailView,
    ItemListsView,
)


# /api/v1/media/
class MediaListView(drf_views.APIView):
    """List media view."""

    serializer_class = PaginatedMediaSerializer

    @extend_schema(
        operation_id="media_list_get",
        summary="Get media list",
        parameters=[
            OpenApiParameter(
                name="exclude",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description=(
                    "Comma-separated list of media types to exclude (excluded"
                    "by default are seasons and episodes)."
                ),
                enum=[media_type.value for media_type in MediaTypes],
            ),
            MediaTypeCompleteQueryParam,
            MediaStatusFilterParam,
            MediaSearchParam,
            MediaSortParam,
            *PAGINATION_PARAMS,
        ],
        responses={
            200: OpenApiResponse(
                PaginatedMediaSerializer,
                description="Successful response",
                examples=[MEDIA_LIST_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def get(self, request):
        """Retrieve the list of media for the authenticated user."""
        user = request.user
        media_type = request.GET.get("media_type")
        status = request.GET.get("status", "")
        search = request.GET.get("search", "")
        sort_filter = request.GET.get("sort", "")
        exclude = parse_excluded_items(request)

        limit, offset = parse_limit_offset(request)

        status = parse_status_param(status)
        if status is None:
            msg = "Invalid status"
            raise ApiError(msg, HTTP.BAD_REQUEST)

        sort, sort_order = parse_sort_filter(sort_filter)

        if media_type:
            validate_media_path(media_type, complete=True)

        try:
            if media_type:
                results = fetch_results_for_type(
                    user,
                    media_type,
                    status,
                    sort,
                    sort_order,
                    search,
                )
            else:
                # Exclude EPISODES and SEASONS from results by default
                # to declutter the results
                results = fetch_results_all_types(
                    user,
                    status,
                    sort,
                    sort_order,
                    search,
                    exclude,
                )
        except InvalidSortError:
            msg = "Invalid sorting"
            raise ApiError(msg, HTTP.BAD_REQUEST) from None

        paginated_data = paginate_data(request, results, limit, offset)
        lists_by_item_id = build_lists_by_item_id(user, paginated_data["results"])
        serialized_data = MixedMediaSerializer(
            paginated_data["results"],
            context={
                "request": request,
                "lists_by_item_id": lists_by_item_id,
            },
            many=True,
        ).data
        paginated_data["results"] = serialized_data
        return Response(paginated_data, status=HTTP.OK)


# /api/v1/media/[media_type]/
class MediaTypeListView(drf_views.APIView):
    """List media by type view."""

    serializer_class = PaginatedMediaSerializer

    @extend_schema(
        operation_id="media_type_list_get",
        summary="Get media list by type",
        parameters=[
            MediaTypeCompleteParam,
            MediaStatusFilterParam,
            MediaSearchParam,
            MediaSortParam,
            *PAGINATION_PARAMS,
        ],
        responses={
            200: OpenApiResponse(
                PaginatedMediaSerializer,
                description="Successful response",
                examples=[MEDIA_LIST_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def get(self, request, media_type):
        """Retrieve the list of media of a specific media type."""
        user = request.user
        status = request.GET.get("status", "")
        search = request.GET.get("search", "")
        sort_filter = request.GET.get("sort", "")
        limit, offset = parse_limit_offset(request)

        status = parse_status_param(status)
        if status is None:
            msg = "Invalid status"
            raise ApiError(msg, HTTP.BAD_REQUEST)

        sort, sort_order = parse_sort_filter(sort_filter)

        validate_media_path(media_type, complete=True)

        try:
            results = fetch_results_for_type(
                user,
                media_type,
                status,
                sort,
                sort_order,
                search,
            )
        except InvalidSortError:
            msg = "Invalid sorting"
            raise ApiError(msg, HTTP.BAD_REQUEST) from None

        paginated_data = paginate_data(request, results, limit, offset)
        lists_by_item_id = build_lists_by_item_id(user, paginated_data["results"])
        serialized_data = MixedMediaSerializer(
            paginated_data["results"],
            context={
                "request": request,
                "lists_by_item_id": lists_by_item_id,
            },
            many=True,
        ).data
        paginated_data["results"] = serialized_data
        return Response(paginated_data, status=HTTP.OK)

    @extend_schema(
        operation_id="media_type_list_post",
        summary="Track a new media item",
        parameters=[MediaTypeCompleteParam],
        request=TrackMediaSerializer,
        responses={
            201: OpenApiResponse(
                MediaSerializer,
                description="Media item tracked successfully",
                examples=[TRACKED_MEDIA_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
            409: ConflictResponse,
        },
    )
    def post(self, request, media_type):
        """Track a new media item of a specific media type."""
        validate_media_path(media_type, complete=True)

        if not request.data:
            msg = "Missing body."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        serializer = TrackMediaSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        data["media_type"] = media_type
        data["status"] = data.get("status") or MediaStatusChoices.PLANNING

        source = data.get("source", Sources.MANUAL.value)

        if source == Sources.MANUAL.value:
            return self._track_manual(request, data)
        return self._track_provider(request, data, media_type, source)

    @staticmethod
    def _track_manual(request, data):
        """Track a manually created media item."""
        try:
            media = tracking.track_manual_media(request.user, data)
        except tracking.InvalidFormError as error:
            raise ValidationError(get_form_errors(error.form)) from None
        except tracking.DuplicateItemError as error:
            media_name = error.item.title
            if error.item.season_number:
                media_name += f" - Season {error.item.season_number}"
            if error.item.episode_number:
                media_name += f" - Episode {error.item.episode_number}"
            msg = f"Conflict. {media_name} already exists."
            raise ApiError(msg, HTTP.CONFLICT) from None

        serialized_data = MediaSerializer(media).data
        return Response(serialized_data, status=HTTP.CREATED)

    @staticmethod
    def _validate_provider_request(media_type, source, data):
        """Raise an ApiError if a provider tracking request is invalid."""
        if not data.get("media_id"):
            msg = "'media_id' is required for provider sources."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        validate_media_path(media_type, source, complete=True)

        required_numbers = {
            MediaTypes.SEASON.value: ("season_number",),
            MediaTypes.EPISODE.value: ("season_number", "episode_number"),
        }.get(media_type, ())
        missing = [field for field in required_numbers if data.get(field) is None]
        if missing:
            msg = f"This field is required to track a {media_type} from a provider."
            raise ValidationError({field: [msg] for field in missing})

    def _track_provider(self, request, data, media_type, source):
        """Track a media item coming from a provider."""
        self._validate_provider_request(media_type, source, data)
        if media_type == MediaTypes.EPISODE.value:
            return self._watch_provider_episode(request, data, source)

        is_season = media_type == MediaTypes.SEASON.value
        try:
            media = tracking.track_media(
                request.user,
                media_type,
                data["media_id"],
                source,
                data,
                data["season_number"] if is_season else None,
            )
        except tracking.InvalidFormError as error:
            raise ValidationError(get_form_errors(error.form)) from None
        except tracking.AlreadyTrackedError as error:
            msg = f"Conflict. {error.item.title} is already tracked."
            raise ApiError(msg, HTTP.CONFLICT) from None

        serialized_data = MixedMediaSerializer(media).data
        return Response(serialized_data, status=HTTP.CREATED)

    @staticmethod
    def _watch_provider_episode(request, data, source):
        """Add a watch of an episode from a provider, tracking its season if needed."""
        form = EpisodeForm(data)
        if not form.is_valid():
            raise ValidationError(get_form_errors(form))

        # Raise a 404 if the provider doesn't have the episode
        fetch_episode_metadata(
            data["media_id"],
            source,
            data["season_number"],
            data["episode_number"],
        )
        episode = tracking.watch_episode(
            request.user,
            data["media_id"],
            source,
            data["season_number"],
            data["episode_number"],
            end_date=form.cleaned_data["end_date"],
            notes=form.cleaned_data["notes"],
        )
        return Response(MixedMediaSerializer(episode).data, status=HTTP.CREATED)


# /api/v1/media/[media_type]/[source]/[media_id]/
class MediaDetailView(drf_views.APIView):
    """Media view."""

    serializer_class = CompleteMediaSerializer

    @extend_schema(
        operation_id="media_detail_delete",
        summary="Delete media",
        parameters=[*MEDIA_PATH_PARAMS],
        responses={
            204: OpenApiResponse(description="Media item deleted successfully"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def delete(self, request, media_type, source, media_id):
        """Delete a tracked media item and all its consumptions."""
        user = request.user

        validate_media_path(media_type, source)

        user_medias = BasicMedia.objects.filter_media(
            user,
            media_id,
            media_type,
            source,
        )

        if not user_medias:
            msg = "Media not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        for media in user_medias:
            media.delete()

        return Response(
            status=HTTP.NO_CONTENT,
        )

    @extend_schema(
        operation_id="media_detail_get",
        summary="Get media details",
        parameters=[*MEDIA_PATH_PARAMS],
        responses={
            200: OpenApiResponse(
                CompleteMediaSerializer,
                description="Successful response",
                examples=[MEDIA_DETAILS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, request, media_type, source, media_id):
        """Retrieve details of a specific media for the authenticated user."""
        validate_media_path(media_type, source)
        media_metadata = services.get_media_metadata(media_type, media_id, source)
        detail = self.get_detail(
            request.user,
            media_type,
            source,
            media_id,
            media_metadata,
        )
        return Response(detail, status=HTTP.OK)

    @extend_schema(
        operation_id="media_detail_patch",
        summary="Update media",
        parameters=[*MEDIA_PATH_PARAMS],
        request=PolymorphicProxySerializer(
            component_name="HistoryUpdateRequest",
            serializers=list(UPDATE_MEDIA_SERIALIZERS.values()),
            resource_type_field_name=None,
        ),
        responses={
            200: OpenApiResponse(
                CompleteMediaSerializer,
                description="Successful response",
                examples=[MEDIA_DETAILS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def patch(self, request, media_type, source, media_id):
        """Update a tracked media item."""
        user = request.user

        validate_media_path(media_type, source)

        user_medias = BasicMedia.objects.filter_media(
            user,
            media_id,
            media_type,
            source,
        )

        if not user_medias:
            msg = "Media not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        media = user_medias[0]

        serializer_class = UPDATE_MEDIA_SERIALIZERS.get(media_type)
        if serializer_class is None:
            msg = "Unsupported media type."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        serializer = serializer_class(data=request.data, instance=media, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        require_update_fields(data)
        form = validate_update(media, data)

        # Fetched before saving, so that nothing is saved if the provider fails
        media_metadata = services.get_media_metadata(media_type, media_id, source)
        save_update(form, "Failed to update media.")

        detail = self.get_detail(user, media_type, source, media_id, media_metadata)
        return Response(detail, status=HTTP.OK)

    @staticmethod
    def get_detail(user, media_type, source, media_id, media_metadata):
        """Return the provider metadata of a media with the user's tracking data.

        The tracking data are the user's consumptions and lists of the media, and
        of its seasons for TV shows.
        """
        user_medias = details.get_user_medias(
            user,
            media_metadata,
            media_type,
            media_id,
            source,
        )

        related = media_metadata.get("related")
        if related:
            related.pop("recommendations", None)

        seasons_by_number = None
        if media_type == MediaTypes.TV.value:
            serie_seasons = list(
                BasicMedia.objects.get_serie_seasons(
                    user,
                    media_id,
                    source,
                ),
            )
            season_lists_by_number = (
                BasicMedia.objects.get_serie_season_lists_by_number(
                    user,
                    serie_seasons,
                )
            )
            for tracked in serie_seasons:
                season_number = getattr(tracked.item, "season_number", None)
                if season_number is not None:
                    tracked.lists = season_lists_by_number.get(season_number, [])

            seasons_by_number = {
                tracked.item.season_number: tracked
                for tracked in serie_seasons
                if getattr(tracked, "item", None) is not None
                and tracked.item.season_number is not None
            }

        return CompleteMediaSerializer(
            {
                "media_metadata": media_metadata,
                "user_medias": user_medias,
                "seasons": seasons_by_number,
                "lists": get_item_lists(user, media_id, source, media_type),
            },
        ).data


# /api/v1/media/[media_type]/[source]/[media_id]/changes_history/
class MediaChangesHistoryView(ChangesHistoryView, scope=MEDIA):
    """Media changes history view."""


# /api/v1/changes_history/[media_type]/[history_id]
class MediaTypeChangesHistoryDetailView(drf_views.APIView):
    """Changes history record view."""

    serializer_class = ChangesHistoryEntrySerializer

    @extend_schema(
        operation_id="changes_history_entry_get",
        summary="Get changes history record",
        parameters=[MediaTypeCompleteParam, history_id_param("retrieve")],
        responses={
            200: OpenApiResponse(
                ChangesHistoryEntrySerializer,
                description="Successful response",
                examples=[CHANGES_HISTORY_RECORD_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def get(self, request, media_type, history_id):
        """Retrieve the changes history record for a specific media."""
        validate_media_path(media_type, complete=True)

        try:
            record = get_changes_history_entry(media_type, history_id, request.user)
        except (ObjectDoesNotExist, ValueError):
            msg = "History record not found"
            raise ApiError(msg, HTTP.NOT_FOUND) from None

        serialized_data = ChangesHistoryEntrySerializer(
            record, context={"media_type": media_type}
        ).data
        return Response(serialized_data, status=HTTP.OK)

    @extend_schema(
        operation_id="changes_history_entry_delete",
        summary="Delete changes history record",
        parameters=[MediaTypeCompleteParam, history_id_param("delete")],
        responses={
            204: OpenApiResponse(
                description="History record deleted successfully",
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def delete(self, request, media_type, history_id):
        """Delete the changes history record for a specific media."""
        validate_media_path(media_type, complete=True)

        try:
            delete_changes_history_entry(media_type, history_id, request.user)
        except (ObjectDoesNotExist, ValueError):
            msg = "History record not found"
            raise ApiError(msg, HTTP.NOT_FOUND) from None

        return Response(status=HTTP.NO_CONTENT)


# /api/v1/media/[media_type]/[source]/[media_id]/history/
class MediaConsumptionHistoryView(ConsumptionHistoryView, scope=MEDIA):
    """Media consumption history view."""

    @extend_schema(
        operation_id="media_consumption_history_post",
        summary="Add a media consumption history entry",
        description=(
            "Records a new, distinct consumption (e.g. a re-watch, re-read or "
            "re-play) instead of updating the existing one. Defaults to status "
            "Completed with `end_date` set to now. The media must already be "
            "tracked (track it first with the media type list POST), otherwise "
            "404. Not available for `tv` (record seasons or episodes)."
        ),
        parameters=MEDIA_PATH_PARAMS,
        request=WatchMediaSerializer,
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
    def post(self, request, media_type, source, media_id):
        """Add a new consumption entry for a media item."""
        validate_media_path(media_type, source)

        if media_type in (MediaTypes.TV.value, MediaTypes.SEASON.value):
            msg = "Consumptions of a tv show are recorded per season or episode."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        serializer = WatchMediaSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data["status"] = data.get("status") or MediaStatusChoices.COMPLETED
        if data["status"] == MediaStatusChoices.COMPLETED:
            data.setdefault("end_date", timezone.now())

        tracked = BasicMedia.objects.filter_media(
            request.user,
            media_id,
            media_type,
            source,
        ).first()
        if tracked is None:
            msg = "Media not found or not tracked."
            raise ApiError(msg, HTTP.NOT_FOUND)

        try:
            media = tracking.add_consumption(request.user, tracked.item, data)
        except tracking.InvalidFormError as error:
            raise ValidationError(get_form_errors(error.form)) from None
        except tracking.AlreadyTrackedError as error:
            msg = f"Conflict. {error.item.title} is already tracked."
            raise ApiError(msg, HTTP.CONFLICT) from None
        return Response(HistorySerializer(media).data, status=HTTP.CREATED)


# /api/v1/media/[media_type]/[source]/[media_id]/history/[consumption_id]/
class MediaConsumptionEntryDetailView(ConsumptionEntryDetailView, scope=MEDIA):
    """Media consumption history entry detail view."""


# /api/v1/media/[media_type]/[source]/[media_id]/lists/
class MediaListsView(ItemListsView, scope=MEDIA):
    """Media lists view."""


# /api/v1/media/[media_type]/[source]/[media_id]/lists/[list_id]/
class MediaListDetailView(ItemListDetailView, scope=MEDIA):
    """Media list detail view."""


# /api/v1/media/[media_type]/[source]/[media_id]/recommendations/
class MediaRecommendationsView(drf_views.APIView):
    """Media recommendations view."""

    serializer_class = RelatedResponseSerializer

    @extend_schema(
        operation_id="media_recommendations_get",
        summary="Get media recommendations",
        parameters=[*MEDIA_PATH_PARAMS],
        responses={
            200: OpenApiResponse(
                RelatedResponseSerializer(many=True),
                description="Successful response",
                examples=[RECOMMENDATIONS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, _, media_type, source, media_id):
        """Retrieve recommendations for a specific media."""
        validate_media_path(media_type, source)

        media_metadata = services.get_media_metadata(media_type, media_id, source)

        recommendations = []
        if (
            "related" in media_metadata
            and media_metadata["related"] is not None
            and "recommendations" in media_metadata["related"]
        ):
            recommendations = media_metadata["related"]["recommendations"]

        serialized_data = RelatedResponseSerializer(recommendations, many=True).data
        return Response(serialized_data, status=HTTP.OK)


# /api/v1/media/[media_type]/[source]/[media_id]/seasons/
class MediaSeasonsView(drf_views.APIView):
    """Media seasons view."""

    serializer_class = PaginatedMediaSerializer

    @staticmethod
    def _get_tracked_by_number(user, media_id, source, season_numbers):
        """Map season number to the user's first tracked season entry."""
        tracked_by_number = {}
        if not season_numbers:
            return tracked_by_number

        tracked_seasons = BasicMedia.objects.get_serie_seasons(
            user,
            media_id,
            source,
            season_numbers=season_numbers,
        )
        for tracked in tracked_seasons:
            item = getattr(tracked, "item", None)
            tracked_number = getattr(item, "season_number", None)
            if (
                tracked_number is not None
                and tracked_number in season_numbers
                and tracked_number not in tracked_by_number
            ):
                tracked_by_number[tracked_number] = tracked
        return tracked_by_number

    @extend_schema(
        operation_id="media_seasons_get",
        summary="Get media seasons",
        parameters=[*MEDIA_PATH_PARAMS, *PAGINATION_PARAMS],
        responses={
            200: OpenApiResponse(
                PaginatedMediaSerializer,
                description="Successful response",
                examples=[SEASONS_EXAMPLE],
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, request, media_type, source, media_id):
        """Retrieve the history timeline for a specific media."""
        user = request.user
        limit, offset = parse_limit_offset(request)

        validate_media_path(media_type, source, child_type=MediaTypes.SEASON.value)

        media_metadata = services.get_media_metadata(media_type, media_id, source)

        seasons = []
        if (
            "related" in media_metadata
            and media_metadata["related"] is not None
            and "seasons" in media_metadata["related"]
        ):
            seasons = media_metadata["related"]["seasons"]

        paginated_data = paginate_data(request, seasons, limit, offset)
        season_numbers = [
            season.get("season_number")
            for season in paginated_data["results"]
            if season.get("season_number") is not None
        ]
        lists_by_number = get_lists_by_number(user, media_id, source, season_numbers)

        items_by_number = {
            item.season_number: item
            for item in Item.objects.filter(
                media_id=media_id,
                source=source,
                media_type=MediaTypes.SEASON.value,
                season_number__in=season_numbers,
            )
        }

        tracked_by_number = self._get_tracked_by_number(
            user,
            media_id,
            source,
            season_numbers,
        )

        season_media_entries = []
        for season in paginated_data["results"]:
            season_number = season.get("season_number")
            tracked = tracked_by_number.get(season_number)
            lists = lists_by_number.get(season_number, [])

            if tracked is not None:
                tracked.lists = lists
                if getattr(tracked, "item", None) is None:
                    tracked.item = items_by_number.get(season_number)
                season_media_entries.append(tracked)
                continue

            item = items_by_number.get(season_number)
            if item is None:
                item = Item(
                    media_id=media_id,
                    source=source,
                    media_type=MediaTypes.SEASON.value,
                    title=season.get("season_title") or season.get("title") or "",
                    image=season.get("image") or settings.IMG_NONE,
                    season_number=season_number,
                )

            season_media_entries.append(
                type(
                    "TempMedia",
                    (),
                    {
                        "id": None,
                        "item": item,
                        "lists": lists,
                        "created_at": None,
                        "score": None,
                        "status": None,
                        "progress": None,
                        "progressed_at": None,
                        "start_date": None,
                        "end_date": None,
                        "notes": None,
                    },
                )(),
            )

        paginated_data["results"] = MediaSerializer(
            season_media_entries,
            many=True,
        ).data
        return Response(paginated_data, status=HTTP.OK)


# /api/v1/media/[media_type]/[source]/[media_id]/sync/
class MediaSyncView(drf_views.APIView):
    """Sync media view."""

    serializer_class = ApiMessageResponseSerializer

    @extend_schema(
        operation_id="media_sync_post",
        summary="Sync media metadata",
        parameters=[*MEDIA_PATH_PARAMS],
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
    def post(self, _, media_type, source, media_id):
        """Trigger sync of metadata from provider (non-manual sources only)."""
        validate_media_path(media_type, source, sync=True)
        sync_item_metadata(media_type, media_id, source)
        return Response(
            {"detail": "Metadata synced successfully."},
            status=HTTP.OK,
        )
