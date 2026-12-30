from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import views as drf_views
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from api.examples import (
    IMPORT_HISTORY_EXAMPLE,
    IMPORT_HISTORY_ITEM_EXAMPLE,
    IMPORT_QUEUED_EXAMPLE,
)
from api.exceptions import ApiError
from api.helpers import paginate_data, parse_limit_offset
from api.schemas import PAGINATION_PARAMS, BadRequestResponse, NotFoundResponse
from api.serializers import (
    ImportFileSerializer,
    ImportHistorySerializer,
    ImportQueuedSerializer,
    PaginatedImportHistorySerializer,
)
from integrations import tasks

QUEUED_DESCRIPTION = "The import runs in the background, and its result is shown there."


def queue_file_import(request, task):
    """Validate the uploaded file and mode, queue the import and return its id."""
    serializer = ImportFileSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    result = task.delay(
        file=serializer.validated_data["file"],
        user_id=request.user.id,
        mode=serializer.validated_data["mode"],
    )
    return Response({"task_id": result.id}, status=HTTP.ACCEPTED)


# /api/v1/me/imports/source/goodreads/
class ImportGoodreadsView(drf_views.APIView):
    """Import of the Goodreads library export."""

    parser_classes = [MultiPartParser]
    serializer_class = ImportFileSerializer

    @extend_schema(
        operation_id="me_imports_source_goodreads_post",
        summary="Import from Goodreads",
        description=(
            "Import books from the CSV export of Goodreads. " + QUEUED_DESCRIPTION
        ),
        request={"multipart/form-data": ImportFileSerializer},
        responses={
            202: OpenApiResponse(
                ImportQueuedSerializer,
                description="Import queued",
                examples=[IMPORT_QUEUED_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Queue the import of a Goodreads CSV file."""
        return queue_file_import(request, tasks.import_goodreads)


# /api/v1/me/imports/source/hltb/
class ImportHltbView(drf_views.APIView):
    """Import of the HowLongToBeat export."""

    parser_classes = [MultiPartParser]
    serializer_class = ImportFileSerializer

    @extend_schema(
        operation_id="me_imports_source_hltb_post",
        summary="Import from HowLongToBeat",
        description=(
            "Import games from the CSV export of HowLongToBeat. " + QUEUED_DESCRIPTION
        ),
        request={"multipart/form-data": ImportFileSerializer},
        responses={
            202: OpenApiResponse(
                ImportQueuedSerializer,
                description="Import queued",
                examples=[IMPORT_QUEUED_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Queue the import of a HowLongToBeat CSV file."""
        return queue_file_import(request, tasks.import_hltb)


# /api/v1/me/imports/source/imdb/
class ImportImdbView(drf_views.APIView):
    """Import of the IMDb export."""

    parser_classes = [MultiPartParser]
    serializer_class = ImportFileSerializer

    @extend_schema(
        operation_id="me_imports_source_imdb_post",
        summary="Import from IMDb",
        description=(
            "Import movies and TV shows from the CSV export of IMDb. "
            + QUEUED_DESCRIPTION
        ),
        request={"multipart/form-data": ImportFileSerializer},
        responses={
            202: OpenApiResponse(
                ImportQueuedSerializer,
                description="Import queued",
                examples=[IMPORT_QUEUED_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Queue the import of an IMDb CSV file."""
        return queue_file_import(request, tasks.import_imdb)


# /api/v1/me/imports/source/netflix/
class ImportNetflixView(drf_views.APIView):
    """Import of the Netflix watch history."""

    parser_classes = [MultiPartParser]
    serializer_class = ImportFileSerializer

    @extend_schema(
        operation_id="me_imports_source_netflix_post",
        summary="Import from Netflix",
        description=(
            "Import movies and TV shows from the watch history CSV of Netflix. "
            + QUEUED_DESCRIPTION
        ),
        request={"multipart/form-data": ImportFileSerializer},
        responses={
            202: OpenApiResponse(
                ImportQueuedSerializer,
                description="Import queued",
                examples=[IMPORT_QUEUED_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Queue the import of a Netflix watch history CSV file."""
        return queue_file_import(request, tasks.import_netflix)


# /api/v1/me/imports/source/trakt/export/
class ImportTraktExportView(drf_views.APIView):
    """Import of the Trakt export archive."""

    parser_classes = [MultiPartParser]
    serializer_class = ImportFileSerializer

    @extend_schema(
        operation_id="me_imports_source_trakt_export_post",
        summary="Import from a Trakt export",
        description=(
            "Import from the zip archive exported from the Trakt website. "
            + QUEUED_DESCRIPTION
        ),
        request={"multipart/form-data": ImportFileSerializer},
        responses={
            202: OpenApiResponse(
                ImportQueuedSerializer,
                description="Import queued",
                examples=[IMPORT_QUEUED_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Queue the import of a Trakt export archive."""
        return queue_file_import(request, tasks.import_trakt)


# /api/v1/me/imports/source/yamtrack/
class ImportYamtrackView(drf_views.APIView):
    """Import of a Yamtrack CSV export."""

    parser_classes = [MultiPartParser]
    serializer_class = ImportFileSerializer

    @extend_schema(
        operation_id="me_imports_source_yamtrack_post",
        summary="Import from Yamtrack",
        description=(
            "Import the CSV file exported by Yamtrack (see `/me/export/csv/`). "
            + QUEUED_DESCRIPTION
        ),
        request={"multipart/form-data": ImportFileSerializer},
        responses={
            202: OpenApiResponse(
                ImportQueuedSerializer,
                description="Import queued",
                examples=[IMPORT_QUEUED_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Queue the import of a Yamtrack CSV file."""
        return queue_file_import(request, tasks.import_yamtrack)


def get_import_history(user):
    """Return the imports of the user, newest first, as the web UI lists them."""
    history = []
    for result in user.get_import_tasks()["results"]:
        task = result["task"]
        status = result["status"].lower()
        if status not in ("started", "success", "failure"):
            status = "pending"
        history.append(
            {
                "task_id": task.task_id,
                "source": result["source"],
                "status": status,
                "summary": result["summary"],
                "errors": result["errors"],
                "created_at": task.date_created,
                "finished_at": task.date_done
                if status in ("success", "failure")
                else None,
            },
        )
    return history


# /api/v1/me/imports/history/
class ImportHistoryView(drf_views.APIView):
    """History of the imports of the authenticated user."""

    serializer_class = PaginatedImportHistorySerializer

    @extend_schema(
        operation_id="me_imports_history_get",
        summary="List the imports",
        description=(
            "The imports of the authenticated user, newest first. Results are kept for "
            "7 days. Imports don't report their progress, so a running import is just "
            "`started`."
        ),
        parameters=PAGINATION_PARAMS,
        responses={
            200: OpenApiResponse(
                PaginatedImportHistorySerializer,
                description="Successful response",
                examples=[IMPORT_HISTORY_EXAMPLE],
            ),
            400: BadRequestResponse,
        },
    )
    def get(self, request):
        """List the imports of the authenticated user."""
        limit, offset = parse_limit_offset(request)
        history = get_import_history(request.user)
        data = paginate_data(request, history, limit, offset)
        serializer = ImportHistorySerializer(data["results"], many=True)
        return Response({**data, "results": serializer.data}, status=HTTP.OK)


# /api/v1/me/imports/history/{task_id}/
class ImportHistoryDetailView(drf_views.APIView):
    """Status and result of an import of the authenticated user."""

    serializer_class = ImportHistorySerializer

    @extend_schema(
        operation_id="me_imports_history_detail_get",
        summary="Get an import",
        description=(
            "The status and result of one import, from the `task_id` returned when "
            "it was queued. Poll it until the status is `success` or `failure`. "
            "Imports of other users return 404."
        ),
        parameters=[
            OpenApiParameter(
                name="task_id",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                description="Id of the import task.",
            ),
        ],
        responses={
            200: OpenApiResponse(
                ImportHistorySerializer,
                description="Successful response",
                examples=[IMPORT_HISTORY_ITEM_EXAMPLE],
            ),
            404: NotFoundResponse,
        },
    )
    def get(self, request, task_id):
        """Return one import of the authenticated user."""
        for item in get_import_history(request.user):
            if item["task_id"] == task_id:
                return Response(ImportHistorySerializer(item).data, status=HTTP.OK)
        msg = "Import not found."
        raise ApiError(msg, HTTP.NOT_FOUND)
