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
from api.helpers import get_timeline
from api.schemas import (
    BadRequestResponse,
)
from api.serializers import (
    StatisticsResponseSerializer,
)
from app.statistics import (
    get_activity_data,
    get_date_range,
    get_media_type_distribution,
    get_score_distribution,
    get_status_distribution,
    get_status_pie_chart_data,
    get_user_media,
)


# /api/v1/statistics/
class StatisticsView(drf_views.APIView):
    """Statistics view."""

    serializer_class = StatisticsResponseSerializer

    @extend_schema(
        operation_id="statistics_get",
        summary="Get user statistics",
        parameters=[
            OpenApiParameter(
                name="start_date",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                description="Filter media started after this date (YYYY-MM-DD)",
            ),
            OpenApiParameter(
                name="end_date",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                description="Filter media started before this date (YYYY-MM-DD)",
            ),
        ],
        responses={
            200: OpenApiResponse(
                StatisticsResponseSerializer,
                description="Successful response",
            ),
            400: BadRequestResponse,
        },
    )
    def get(self, request):
        """Retrieve statistics for the authenticated user."""
        user = request.user
        try:
            start_datetime, end_datetime = get_date_range(
                request.GET.get("start_date"),
                request.GET.get("end_date"),
            )
        except ValueError:
            msg = "Invalid date format."
            raise ApiError(msg, HTTP.BAD_REQUEST) from None
        start_date = start_datetime.date() if start_datetime else None
        end_date = end_datetime.date() if end_datetime else None

        user_media, media_count = get_user_media(
            user,
            start_datetime,
            end_datetime,
        )
        media_type_distribution = get_media_type_distribution(
            media_count,
        )
        score_distribution, top_rated = get_score_distribution(user_media)
        status_distribution = get_status_distribution(user_media)
        status_pie_chart_data = get_status_pie_chart_data(
            status_distribution,
        )
        timeline = get_timeline(user_media)
        activity_data = get_activity_data(request.user, start_datetime, end_datetime)

        statistics = StatisticsResponseSerializer(
            {
                "start_date": start_date,
                "end_date": end_date,
                "media_count": media_count,
                "activity_data": activity_data,
                "media_type_distribution": media_type_distribution,
                "score_distribution": score_distribution,
                "top_rated": top_rated,
                "status_distribution": status_distribution,
                "status_pie_chart_data": status_pie_chart_data,
                "timeline": timeline or {},
            },
        ).data

        return Response(statistics, status=HTTP.OK)
