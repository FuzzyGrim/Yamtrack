from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import views as drf_views

from integrations import exports


# /api/v1/me/export/csv/
class ExportCsvView(drf_views.APIView):
    """CSV export of the media of the authenticated user."""

    @extend_schema(
        operation_id="me_export_csv_get",
        summary="Export the tracked media as CSV",
        description=(
            "Download every tracked item of the authenticated user as a CSV file."
        ),
        responses={
            (200, "text/csv"): OpenApiResponse(
                OpenApiTypes.STR,
                description="CSV file, sent as an attachment",
            ),
        },
    )
    def get(self, request):
        """Stream the CSV export of the authenticated user."""
        return exports.csv_response(request.user)
