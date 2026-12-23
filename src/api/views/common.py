"""Small helpers of the write and detail views; their replies are plain objects."""

from http import HTTPStatus as HTTP  # noqa: N814
from types import SimpleNamespace

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from api.exceptions import ApiError
from api.schemas import BadRequestResponse, NotFoundResponse
from api.scopes import LibraryView, ListensView

from .pages import page_response


def doc(operation_id, summary, request=None, status=200):
    """Document a route whose reply is a plain JSON object."""
    reply = None if status == HTTP.NO_CONTENT else OpenApiTypes.OBJECT
    return extend_schema(
        operation_id=operation_id,
        summary=summary,
        request=request,
        responses={
            status: OpenApiResponse(reply, description="Successful response"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )


class Library(LibraryView):
    """A library view with plain object replies."""

    serializer_class = None


class Music(ListensView):
    """Listening data: reading needs listens:read, changing it library:write.

    A scrobbler's key (listens:submit) can only add listens, never edit or delete.
    """

    serializer_class = None
    write_scope = "library:write"


def found(queryset, **where):
    """Return the one row, or raise a 404."""
    row = queryset.filter(**where).first()
    if row is None:
        msg = f"{queryset.model.__name__} not found."
        raise ApiError(msg, HTTP.NOT_FOUND)
    return row


def refuse(message, status=HTTP.BAD_REQUEST):
    """Stop with an error reply."""
    raise ApiError(message, status)


def page(request, queryset, shape):
    """Return one limit/offset page, each row turned into a dict by shape."""
    return page_response(
        request,
        queryset,
        lambda rows, **_: SimpleNamespace(data=[shape(row) for row in rows]),
    )


def no_content():
    """Return an empty 204."""
    return Response(status=HTTP.NO_CONTENT)
