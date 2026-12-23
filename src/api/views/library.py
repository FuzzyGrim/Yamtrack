"""Ownership: entitlements, possessions and availability."""

from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response

from api.exceptions import ApiError
from api.schemas import BadRequestResponse, NotFoundResponse, list_path_param
from api.scopes import LibraryView
from api.serializers_read import (
    AvailabilitySerializer,
    EntitlementInputSerializer,
    EntitlementSerializer,
    PaginatedAvailabilitySerializer,
    PaginatedEntitlementsSerializer,
    PaginatedPossessionsSerializer,
    PossessionInputSerializer,
    PossessionSerializer,
)
from ownership.models import Availability, Entitlement, Possession

from .pages import page_response, page_schema
from .works import get_work, validated


def _owned(request, model, filters=()):
    """Return the user's rows of an ownership model, by work title."""
    rows = model.objects.filter(user=request.user)
    for name in filters:
        if value := request.GET.get(name):
            rows = rows.filter(**{name: value})
    return rows.select_related("work__item").order_by("work__title", "id")


def _text_param(name):
    """Build an exact-match query filter parameter."""
    return OpenApiParameter(name=name, location=OpenApiParameter.QUERY)


# /api/v1/library/entitlements/
class EntitlementsView(LibraryView):
    """What the user has a right to access."""

    serializer_class = PaginatedEntitlementsSerializer

    @page_schema(
        "library_entitlements_get",
        "Get entitlements",
        PaginatedEntitlementsSerializer,
        [_text_param("store"), _text_param("kind"), _text_param("state")],
    )
    def get(self, request):
        """Retrieve the user's entitlements."""
        rows = _owned(request, Entitlement, ("store", "kind"))
        if state := request.GET.get("state"):
            rows = rows.filter(status=state)
        return page_response(request, rows, EntitlementSerializer)

    @extend_schema(
        operation_id="library_entitlements_post",
        summary="Add an entitlement",
        request=EntitlementInputSerializer,
        responses={
            201: OpenApiResponse(EntitlementSerializer, description="Added"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(self, request):
        """Record a right to access a work."""
        data = validated(EntitlementInputSerializer, request)
        if "work_id" not in data:
            msg = "work_id is required."
            raise ApiError(msg, HTTP.BAD_REQUEST)
        row = Entitlement.objects.create(
            user=request.user,
            work=get_work(data.pop("work_id")),
            source="api",
            **data,
        )
        return Response(EntitlementSerializer(row).data, status=HTTP.CREATED)


# /api/v1/library/entitlements/[entitlement_id]/
class EntitlementDetailView(LibraryView):
    """Change or remove one entitlement."""

    serializer_class = EntitlementSerializer

    def _mine(self, request, entitlement_id):
        row = Entitlement.objects.filter(user=request.user, pk=entitlement_id).first()
        if row is None:
            msg = "Entitlement not found."
            raise ApiError(msg, HTTP.NOT_FOUND)
        return row

    @extend_schema(
        operation_id="library_entitlement_patch",
        summary="Edit an entitlement",
        parameters=[list_path_param("entitlement_id", "The ID of the entitlement.")],
        request=EntitlementInputSerializer,
        responses={
            200: EntitlementSerializer,
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def patch(self, request, entitlement_id):
        """Edit it: status expired or revoked disposes of it, hidden unpublishes."""
        row = self._mine(request, entitlement_id)
        body = EntitlementInputSerializer(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        data.pop("work_id", None)
        for name, value in data.items():
            setattr(row, name, value)
        row.save()
        return Response(EntitlementSerializer(row).data)

    @extend_schema(
        operation_id="library_entitlement_delete",
        summary="Delete an entitlement",
        parameters=[list_path_param("entitlement_id", "The ID of the entitlement.")],
        responses={204: None, 404: NotFoundResponse},
    )
    def delete(self, request, entitlement_id):
        """Delete one entered by mistake."""
        self._mine(request, entitlement_id).delete()
        return Response(status=HTTP.NO_CONTENT)


# /api/v1/library/possessions/
class PossessionsView(LibraryView):
    """Physical copies and local files."""

    serializer_class = PaginatedPossessionsSerializer

    @page_schema(
        "library_possessions_get",
        "Get possessions",
        PaginatedPossessionsSerializer,
        [_text_param("form")],
    )
    def get(self, request):
        """Retrieve the user's possessions."""
        rows = _owned(request, Possession, ("form",))
        return page_response(request, rows, PossessionSerializer)

    @extend_schema(
        operation_id="library_possessions_post",
        summary="Add a copy",
        request=PossessionInputSerializer,
        responses={
            201: OpenApiResponse(PossessionSerializer, description="Added"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(self, request):
        """Record a physical copy or file of a work."""
        data = validated(PossessionInputSerializer, request)
        if "work_id" not in data:
            msg = "work_id is required."
            raise ApiError(msg, HTTP.BAD_REQUEST)
        work = get_work(data.pop("work_id"))
        row = Possession.objects.create(user=request.user, work=work, **data)
        return Response(PossessionSerializer(row).data, status=HTTP.CREATED)


# /api/v1/library/possessions/[possession_id]/
class PossessionDetailView(LibraryView):
    """One of my copies."""

    serializer_class = PossessionInputSerializer

    def _mine(self, request, possession_id):
        row = Possession.objects.filter(pk=possession_id, user=request.user).first()
        if row is None:
            msg = "Copy not found."
            raise ApiError(msg, HTTP.NOT_FOUND)
        return row

    @extend_schema(
        operation_id="library_possession_patch",
        summary="Change or dispose of a copy",
        parameters=[list_path_param("possession_id", "The ID of the copy.")],
        request=PossessionInputSerializer,
        responses={
            200: PossessionSerializer,
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def patch(self, request, possession_id):
        """Change fields; set disposed_on to dispose of the copy."""
        row = self._mine(request, possession_id)
        body = PossessionInputSerializer(row, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        body.validated_data.pop("work_id", None)  # a copy never moves
        body.save()
        return Response(PossessionSerializer(row).data)

    @extend_schema(
        operation_id="library_possession_delete",
        summary="Delete a copy",
        parameters=[list_path_param("possession_id", "The ID of the copy.")],
        responses={204: None, 404: NotFoundResponse},
    )
    def delete(self, request, possession_id):
        """Delete a copy entered by mistake."""
        self._mine(request, possession_id).delete()
        return Response(status=HTTP.NO_CONTENT)


# /api/v1/library/availability/
class AvailabilityView(LibraryView):
    """What the user's servers and services hold."""

    serializer_class = PaginatedAvailabilitySerializer

    @page_schema(
        "library_availability_get",
        "Get availability",
        PaginatedAvailabilitySerializer,
        [_text_param("system")],
    )
    def get(self, request):
        """Retrieve the mirrored availability rows."""
        rows = _owned(request, Availability, ("system",))
        return page_response(request, rows, AvailabilitySerializer)
