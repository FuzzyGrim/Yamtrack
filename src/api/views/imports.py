from http import HTTPStatus as HTTP  # noqa: N814

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import views as drf_views
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from api.examples import IMPORT_QUEUED_EXAMPLE
from api.schemas import BadRequestResponse
from api.serializers import ImportFileSerializer, ImportQueuedSerializer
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
