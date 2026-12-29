from http import HTTPStatus as HTTP  # noqa: N814

from django.contrib.auth import get_user_model
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import views as drf_views
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from api.examples import MEDIA_LIST_EXAMPLE, PUBLIC_PROFILE_EXAMPLE
from api.exceptions import ApiError
from api.helpers import validate_media_path
from api.schemas import (
    PAGINATION_PARAMS,
    BadRequestResponse,
    MediaSearchParam,
    MediaSortParam,
    MediaStatusFilterParam,
    MediaTypeCompleteParam,
    NotFoundResponse,
    UsernameParam,
)
from api.serializers import PaginatedMediaSerializer, PublicProfileSerializer

from .media import get_media_type_page

User = get_user_model()


def get_visible_user(request, username):
    """Return the user named `username` if the requester can see their profile."""
    user = User.objects.filter(username=username).first()
    if user is None or (user.profile_private and request.user != user):
        msg = "User not found."
        raise ApiError(msg, HTTP.NOT_FOUND)
    return user


# /api/v1/users/[username]/
class UserProfileView(drf_views.APIView):
    """Public profile of a user."""

    permission_classes = [AllowAny]
    serializer_class = PublicProfileSerializer

    @extend_schema(
        operation_id="user_profile_get",
        summary="Get a public profile",
        description=(
            "Doesn't require authentication, but an invalid API key returns 401. "
            "Private profiles return 404, as if the user didn't exist, except to "
            "their owner."
        ),
        parameters=[UsernameParam],
        responses={
            200: OpenApiResponse(
                PublicProfileSerializer,
                description="Successful response",
                examples=[PUBLIC_PROFILE_EXAMPLE],
            ),
            404: NotFoundResponse,
        },
    )
    def get(self, request, username):
        """Return the public information of a user."""
        user = get_visible_user(request, username)
        return Response(PublicProfileSerializer(user).data, status=HTTP.OK)


# /api/v1/users/[username]/media/[media_type]/
class UserMediaTypeListView(drf_views.APIView):
    """Media of a type of a user with a public profile."""

    permission_classes = [AllowAny]
    serializer_class = PaginatedMediaSerializer

    @extend_schema(
        operation_id="user_media_type_list_get",
        summary="Get the media list by type of a public profile",
        description=(
            "Doesn't require authentication, but an invalid API key returns 401. "
            "Private profiles, and media types the user disabled, return 404 "
            "except to their owner. The lists and the notes of the media are "
            "only shown to their owner, and `search` only looks in the notes for "
            "them."
        ),
        parameters=[
            UsernameParam,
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
            404: NotFoundResponse,
        },
    )
    def get(self, request, username, media_type):
        """Retrieve the media of a type of a public profile."""
        user = get_visible_user(request, username)
        validate_media_path(media_type, complete=True)
        is_owner = request.user == user
        if not is_owner and media_type not in user.get_enabled_media_types():
            msg = "Media type not found."
            raise ApiError(msg, HTTP.NOT_FOUND)

        return Response(
            get_media_type_page(request, user, media_type, is_owner=is_owner),
            status=HTTP.OK,
        )
