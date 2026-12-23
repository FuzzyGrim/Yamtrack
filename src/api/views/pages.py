"""The shared shape of the paginated read endpoints."""

from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from api.helpers import paginate_data, parse_limit_offset
from api.schemas import PAGINATION_PARAMS, BadRequestResponse


def page_response(request, queryset, serializer):
    """Return one limit/offset page of an ordered queryset."""
    limit, offset = parse_limit_offset(request)
    data = paginate_data(
        request,
        queryset[offset : offset + limit],
        limit,
        offset,
        total=len(queryset) if isinstance(queryset, list) else queryset.count(),
        sliced=True,
    )
    data["results"] = serializer(data["results"], many=True).data
    return Response(data, status=HTTP.OK)


def page_schema(operation_id, summary, response, parameters=(), **responses):
    """Document a paginated GET; extra responses are keyed like `code_404`."""
    return extend_schema(
        operation_id=operation_id,
        summary=summary,
        parameters=[*parameters, *PAGINATION_PARAMS],
        responses={
            200: OpenApiResponse(response, description="Successful response"),
            400: BadRequestResponse,
            **{int(code[5:]): value for code, value in responses.items()},
        },
    )
