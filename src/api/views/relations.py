"""Relations between works, and franchises."""

from http import HTTPStatus as HTTP  # noqa: N814

from django.db.models import Q
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from api.exceptions import ApiError
from api.schemas import NotFoundResponse, list_path_param
from api.scopes import LibraryView
from api.serializers_read import (
    FranchiseDetailSerializer,
    FranchiseSerializer,
    PaginatedFranchisesSerializer,
    PaginatedRelationsSerializer,
    WorkRelationSerializer,
)
from catalog.models import Work
from relations.models import Franchise, Relation
from relations.sources import link
from relations.views import _subtree_ids

from .common import Library, doc, found, page, refuse
from .pages import page_response, page_schema
from .works import get_work, validated


class RelationInputSerializer(serializers.Serializer):
    """A typed link between two works."""

    from_work_id = serializers.IntegerField()
    to_work_id = serializers.IntegerField()
    type = serializers.ChoiceField(choices=Relation.Type.choices)


class RelationDecisionSerializer(serializers.Serializer):
    """A review verdict."""

    status = serializers.ChoiceField(choices=["accepted", "rejected"])


class FranchiseParentSerializer(serializers.Serializer):
    """The franchise to sit under."""

    parent_id = serializers.IntegerField(allow_null=True)


# /api/v1/works/[work_id]/relations/
class WorkRelationsView(LibraryView):
    """Relations of one work, both directions, rejected ones left out."""

    serializer_class = PaginatedRelationsSerializer

    @page_schema(
        "work_relations_get",
        "Get the relations of a work",
        PaginatedRelationsSerializer,
        [list_path_param("work_id", "The ID of the work.")],
        code_404=NotFoundResponse,
    )
    def get(self, request, work_id):
        """Retrieve the relations of a work."""
        if not Work.objects.filter(pk=work_id).exists():
            msg = "Work not found."
            raise ApiError(msg, HTTP.NOT_FOUND)
        rows = (
            Relation.objects.filter(Q(from_work=work_id) | Q(to_work=work_id))
            .exclude(status=Relation.Status.REJECTED)
            .select_related("from_work__item", "to_work__item")
            .order_by("type", "id")
        )

        def serialize(page, *, many):
            for row in page:
                out = row.from_work_id == int(work_id)
                row.direction = "out" if out else "in"
                row.work = row.to_work if out else row.from_work
            return WorkRelationSerializer(page, many=many)

        return page_response(request, rows, serialize)


# /api/v1/franchises/
class FranchisesView(LibraryView):
    """Franchises and series."""

    serializer_class = PaginatedFranchisesSerializer

    @page_schema("franchises_get", "Get franchises", PaginatedFranchisesSerializer)
    def get(self, request):
        """Retrieve all franchises and series."""
        rows = Franchise.objects.order_by("name", "id")
        return page_response(request, rows, FranchiseSerializer)


# /api/v1/franchises/[franchise_id]/
class FranchiseDetailView(LibraryView):
    """One franchise with its direct children and works."""

    serializer_class = FranchiseDetailSerializer

    @extend_schema(
        operation_id="franchise_detail_get",
        summary="Get a franchise",
        parameters=[list_path_param("franchise_id", "The ID of the franchise.")],
        responses={
            200: OpenApiResponse(FranchiseDetailSerializer, description="OK"),
            404: NotFoundResponse,
        },
    )
    def get(self, request, franchise_id):  # noqa: ARG002
        """Retrieve a franchise."""
        node = Franchise.objects.filter(pk=franchise_id).first()
        if node is None:
            msg = "Franchise not found."
            raise ApiError(msg, HTTP.NOT_FOUND)
        node.works = Work.objects.filter(franchises__franchise=node).select_related(
            "item",
        )
        return Response(FranchiseDetailSerializer(node).data, status=HTTP.OK)

    @doc("franchise_patch", "Move a franchise", FranchiseParentSerializer)
    def patch(self, request, franchise_id):
        """Put it under another franchise, or at the top with null."""
        node = found(Franchise.objects.all(), pk=franchise_id)
        pick = validated(FranchiseParentSerializer, request)["parent_id"]
        parent = None if pick is None else found(Franchise.objects.all(), pk=pick)
        if parent and parent.pk in _subtree_ids(node):
            refuse("A franchise cannot sit inside itself.")
        node.parent = parent
        node.save(update_fields=["parent"])
        return Response({"id": node.pk, "parent_id": node.parent_id})


def _relation(row):
    return {
        "id": row.pk,
        "from_work_id": row.from_work_id,
        "to_work_id": row.to_work_id,
        "type": row.type,
        "status": row.status,
        "source": row.source,
    }


# /api/v1/relations/
class RelationsView(Library):
    """Relations to review, and adding one."""

    @doc("relations_get", "Get relations waiting for a decision")
    def get(self, request):
        """List harvested and suggested relations."""
        rows = Relation.objects.filter(
            status__in=(Relation.Status.HARVESTED, Relation.Status.SUGGESTED)
        ).order_by("id")
        return page(request, rows, _relation)

    @doc("relations_post", "Add a relation", RelationInputSerializer, status=201)
    def post(self, request):
        """Link two works with a type."""
        data = validated(RelationInputSerializer, request)
        source, target = (
            get_work(data["from_work_id"]),
            get_work(data["to_work_id"]),
        )
        if source.pk == target.pk:
            refuse("Pick two different works.")
        row = link(source, target, data["type"])
        return Response(_relation(row), status=HTTP.CREATED)


# /api/v1/relations/[relation_id]/
class RelationDetailView(Library):
    """Accept or reject a relation."""

    @doc("relation_patch", "Decide a relation", RelationDecisionSerializer)
    def patch(self, request, relation_id):
        """Set accepted or rejected."""
        row = found(Relation.objects.all(), pk=relation_id)
        row.status = validated(RelationDecisionSerializer, request)["status"]
        row.save(update_fields=["status"])
        return Response(_relation(row))
