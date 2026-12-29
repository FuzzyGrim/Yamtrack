import logging
from http import HTTPStatus as HTTP  # noqa: N814

from django.core.cache import cache
from django.db import IntegrityError
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import views as drf_views
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.examples import ACCOUNT_EXAMPLE, SEARCH_CACHE_EXAMPLE, TOKEN_EXAMPLE
from api.helpers import forbid_demo_user, get_form_errors, require_update_fields
from api.schemas import BadRequestResponse, ForbiddenResponse
from api.serializers import (
    AccountSerializer,
    AccountUpdateSerializer,
    PasswordChangeSerializer,
    SearchCacheSerializer,
    TokenSerializer,
)
from users.forms import PasswordChangeForm, UserUpdateForm

logger = logging.getLogger(__name__)


# /api/v1/me/
class AccountView(drf_views.APIView):
    """Account of the authenticated user."""

    serializer_class = AccountSerializer

    @extend_schema(
        operation_id="me_get",
        summary="Get the account",
        responses={
            200: OpenApiResponse(
                AccountSerializer,
                description="Successful response",
                examples=[ACCOUNT_EXAMPLE],
            ),
        },
    )
    def get(self, request):
        """Return the account of the authenticated user."""
        return Response(AccountSerializer(request.user).data, status=HTTP.OK)

    @extend_schema(
        operation_id="me_patch",
        summary="Update the account",
        description=(
            "Change the username or the profile visibility, as the account page of "
            "the web UI does. Only the sent fields are updated. Demo accounts can't "
            "change their account."
        ),
        request=AccountUpdateSerializer,
        responses={
            200: OpenApiResponse(
                AccountSerializer,
                description="Account updated",
                examples=[ACCOUNT_EXAMPLE],
            ),
            400: BadRequestResponse,
            403: ForbiddenResponse,
        },
    )
    def patch(self, request):
        """Update the username or the profile visibility."""
        forbid_demo_user(request.user)
        serializer = AccountUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        require_update_fields(serializer.validated_data)

        data = {
            "username": request.user.username,
            "profile_private": request.user.profile_private,
            **serializer.validated_data,
        }
        form = UserUpdateForm(data, instance=request.user)
        if not form.is_valid():
            raise ValidationError(get_form_errors(form))
        user = form.save()
        logger.info("Successful profile change for user: %s", user.username)
        return Response(AccountSerializer(user).data, status=HTTP.OK)


# /api/v1/me/password/
class PasswordView(drf_views.APIView):
    """Password of the authenticated user."""

    serializer_class = PasswordChangeSerializer

    @extend_schema(
        operation_id="me_password_post",
        summary="Change the password",
        description=(
            "The new password is checked like in the web UI. The API token doesn't "
            "change, while the web sessions are signed out. Demo accounts can't "
            "change their password."
        ),
        request=PasswordChangeSerializer,
        responses={
            204: OpenApiResponse(description="Password changed"),
            400: BadRequestResponse,
            403: ForbiddenResponse,
        },
    )
    def post(self, request):
        """Change the password of the authenticated user."""
        forbid_demo_user(request.user)
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_password = serializer.validated_data["new_password"]
        form = PasswordChangeForm(
            user=request.user,
            data={
                "old_password": serializer.validated_data["old_password"],
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        if not form.is_valid():
            errors = {}
            for field, messages in get_form_errors(form).items():
                name = "new_password" if field.startswith("new_password") else field
                errors.setdefault(name, []).extend(messages)
            raise ValidationError(errors)
        form.save()
        logger.info("Successful password change for user: %s", request.user.username)
        return Response(status=HTTP.NO_CONTENT)


# /api/v1/me/token/
class TokenView(drf_views.APIView):
    """API token of the authenticated user."""

    serializer_class = TokenSerializer

    @extend_schema(
        operation_id="me_token_post",
        summary="Regenerate the API token",
        description=(
            "The previous token stops working immediately, so the next requests "
            "have to use the returned one. The webhook URLs (Plex, Jellyfin and "
            "Emby) and the calendar link also change, so they have to be set up "
            "again."
        ),
        request=None,
        responses={
            200: OpenApiResponse(
                TokenSerializer,
                description="Token regenerated",
                examples=[TOKEN_EXAMPLE],
            ),
        },
    )
    def post(self, request):
        """Generate a new API token for the authenticated user."""
        while True:
            try:
                request.user.regenerate_token()
                break
            except IntegrityError:
                continue
        return Response({"token": request.user.token}, status=HTTP.OK)


# /api/v1/me/search-cache/
class SearchCacheView(drf_views.APIView):
    """Cache of the provider searches."""

    serializer_class = SearchCacheSerializer

    @extend_schema(
        operation_id="me_search_cache_delete",
        summary="Clear the search cache",
        description=(
            "Delete the cached provider search results, as the advanced settings "
            "page of the web UI does. The cache is shared by all the users."
        ),
        responses={
            200: OpenApiResponse(
                SearchCacheSerializer,
                description="Search cache cleared",
                examples=[SEARCH_CACHE_EXAMPLE],
            ),
        },
    )
    def delete(self, request):  # noqa: ARG002
        """Delete all the cached search results."""
        deleted = cache.delete_pattern("search_*")
        logger.info("Successfully cleared %s search entries", deleted)
        return Response({"deleted": deleted}, status=HTTP.OK)
