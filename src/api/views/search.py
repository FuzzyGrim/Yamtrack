from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from rest_framework import views as drf_views
from rest_framework.response import Response

from api.exceptions import ApiError
from api.helpers import (
    SOURCES_COMPLETE_VALID_LIST,
    fetch_search_results,
    paginate_data,
    parse_limit_offset,
    validate_media_path,
)
from api.schemas import (
    PAGINATION_PARAMS,
    BadGatewayResponse,
    BadRequestResponse,
    MediaTypeParam,
    NotFoundResponse,
)
from api.serializers import (
    MediaSerializer,
    SearchMediaSerializer,
    SearchResponseSerializer,
)
from app.models import MediaTypes, Sources


# /api/v1/search/[media_type]/
class SearchProviderView(drf_views.APIView):
    """Search view."""

    serializer_class = MediaSerializer

    @extend_schema(
        operation_id="search_get",
        summary="Search for media",
        parameters=[
            MediaTypeParam,
            OpenApiParameter(
                name="search",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Search query. It can't be blank.",
            ),
            OpenApiParameter(
                name="source",
                type=OpenApiTypes.STR,
                enum=SOURCES_COMPLETE_VALID_LIST,
                location=OpenApiParameter.QUERY,
                description="Source of the media",
            ),
            *PAGINATION_PARAMS,
        ],
        responses={
            200: OpenApiResponse(
                SearchResponseSerializer,
            ),
            400: BadRequestResponse,
            404: NotFoundResponse,
            502: BadGatewayResponse,
        },
    )
    def get(self, request, media_type):
        """Search for media using the specified provider."""
        search = request.GET.get("search", "").strip()
        source = request.GET.get("source", None)
        limit, offset = parse_limit_offset(request)

        validate_media_path(media_type, source or None, complete=True)
        if media_type in (MediaTypes.SEASON.value, MediaTypes.EPISODE.value):
            # Since data of seasons and episodes (title, author, description,
            # etc.) is not saved in the db but retrieved every time, it's not
            # possible to search for them
            msg = f"Search for {media_type} is not supported."
            raise ApiError(msg, HTTP.BAD_REQUEST)
        if not search:
            msg = "The search query can't be blank."
            raise ApiError(msg, HTTP.BAD_REQUEST)

        presliced = source == Sources.MANUAL.value

        results, total = fetch_search_results(
            media_type,
            search,
            source,
            limit,
            offset,
            request.user,
            presliced=presliced,
        )

        paginated_data = paginate_data(
            request,
            results,
            limit,
            offset,
            total=total,
            sliced=presliced,
        )
        paginated_data["results"] = SearchMediaSerializer(
            paginated_data["results"],
            many=True,
        ).data
        return Response(paginated_data, status=HTTP.OK)
