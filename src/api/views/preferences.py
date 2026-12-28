from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import views as drf_views
from rest_framework.response import Response

from api.examples import PREFERENCES_EXAMPLE, WEBUI_PREFERENCES_EXAMPLE
from api.helpers import forbid_demo_user, require_update_fields
from api.schemas import BadGatewayResponse, BadRequestResponse, ForbiddenResponse
from api.serializers import PreferencesSerializer, WebUIPreferencesSerializer

PATCH_DESCRIPTION = (
    "Only the sent fields are updated. Invalid values return 400, while the web "
    "UI ignores them. Demo accounts can't change their preferences."
)


# /api/v1/me/preferences/
class PreferencesView(drf_views.APIView):
    """Preferences that also change what the API returns."""

    serializer_class = PreferencesSerializer

    @extend_schema(
        operation_id="me_preferences_get",
        summary="Get the general preferences",
        description=(
            "Preferences that also change what the API returns, such as the "
            "enabled media types and whether the search shows adult titles."
        ),
        responses={
            200: OpenApiResponse(
                PreferencesSerializer,
                description="Successful response",
                examples=[PREFERENCES_EXAMPLE],
            ),
        },
    )
    def get(self, request):
        """Return the general preferences."""
        return Response(PreferencesSerializer(request.user).data, status=HTTP.OK)

    @extend_schema(
        operation_id="me_preferences_patch",
        summary="Update the general preferences",
        description=PATCH_DESCRIPTION
        + " Setting `watch_provider_region` fetches the regions from TMDB.",
        request=PreferencesSerializer,
        responses={
            200: OpenApiResponse(
                PreferencesSerializer,
                description="Preferences updated",
                examples=[PREFERENCES_EXAMPLE],
            ),
            400: BadRequestResponse,
            403: ForbiddenResponse,
            502: BadGatewayResponse,
        },
    )
    def patch(self, request):
        """Update the sent general preferences."""
        forbid_demo_user(request.user)
        serializer = PreferencesSerializer(
            request.user, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        require_update_fields(serializer.validated_data)
        serializer.save()
        return Response(serializer.data, status=HTTP.OK)


# /api/v1/me/preferences/webui/
class WebUIPreferencesView(drf_views.APIView):
    """Preferences that only change the web UI."""

    serializer_class = WebUIPreferencesSerializer

    @extend_schema(
        operation_id="me_preferences_webui_get",
        summary="Get the web UI preferences",
        description=(
            "Preferences that only change how the web UI looks or behaves, such "
            "as the layout, sort and status filter of each media list."
        ),
        responses={
            200: OpenApiResponse(
                WebUIPreferencesSerializer,
                description="Successful response",
                examples=[WEBUI_PREFERENCES_EXAMPLE],
            ),
        },
    )
    def get(self, request):
        """Return the web UI preferences."""
        return Response(WebUIPreferencesSerializer(request.user).data, status=HTTP.OK)

    @extend_schema(
        operation_id="me_preferences_webui_patch",
        summary="Update the web UI preferences",
        description=PATCH_DESCRIPTION,
        request=WebUIPreferencesSerializer,
        responses={
            200: OpenApiResponse(
                WebUIPreferencesSerializer,
                description="Preferences updated",
                examples=[WEBUI_PREFERENCES_EXAMPLE],
            ),
            400: BadRequestResponse,
            403: ForbiddenResponse,
        },
    )
    def patch(self, request):
        """Update the sent web UI preferences."""
        forbid_demo_user(request.user)
        serializer = WebUIPreferencesSerializer(
            request.user, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        require_update_fields(serializer.validated_data)
        serializer.save()
        return Response(serializer.data, status=HTTP.OK)
