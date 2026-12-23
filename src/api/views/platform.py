"""Sports events, plugins and exports."""

from http import HTTPStatus as HTTP  # noqa: N814

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from api.exceptions import ApiError
from api.schemas import BadRequestResponse, NotFoundResponse
from api.scopes import LibraryView
from api.serializers_read import (
    PaginatedSportEventsSerializer,
    PluginSerializer,
    SportEventInputSerializer,
    SportEventSerializer,
)
from integrations import exports, exports_services
from integrations import tasks as tasks_in
from ledger import policy
from ledger.jsonl_export import export_jsonl
from ledger.jsonl_import import import_jsonl
from ledger.markdown import export_markdown, import_markdown
from ledger.vault import export_vault, import_vault
from plugins.views import catalogue
from sports import services, tasks
from sports.models import Attendance, Event, Follow

from .common import Library, doc, found, no_content, page, refuse
from .pages import page_response, page_schema
from .works import validated

EXPORTS = {
    "csv": ("medialedger.csv", "text/csv", lambda u: "".join(exports.generate_rows(u))),
    "jsonl": (
        "medialedger.jsonl",
        "application/x-ndjson",
        lambda u: "".join(f"{line}\n" for line in export_jsonl(u)),
    ),
    "letterboxd": ("letterboxd.csv", "text/csv", exports_services.letterboxd_csv),
    "goodreads": ("goodreads.csv", "text/csv", exports_services.goodreads_csv),
    "mal-anime": (
        "mal-anime.xml",
        "application/xml",
        lambda u: exports_services.mal_xml(u, "anime"),
    ),
    "mal-manga": (
        "mal-manga.xml",
        "application/xml",
        lambda u: exports_services.mal_xml(u, "manga"),
    ),
    "vault": ("medialedger-vault.zip", "application/zip", export_vault),
    "markdown": ("medialedger-markdown.zip", "application/zip", export_markdown),
}


# /api/v1/sports/events/
class SportsEventsView(LibraryView):
    """Matches, races, concerts and plays."""

    serializer_class = PaginatedSportEventsSerializer

    @page_schema(
        "sports_events_get",
        "Get events",
        PaginatedSportEventsSerializer,
        [
            OpenApiParameter(
                name="followed",
                description="1 for followed and logged events only.",
                location=OpenApiParameter.QUERY,
            )
        ],
    )
    def get(self, request):
        """List events; results are included, so hide them on your side if needed."""
        if request.GET.get("followed") == "1":
            rows = services.followed_events(request.user)
        else:
            rows = Event.objects.order_by("-starts_at", "-id")
        return page_response(request, rows, SportEventSerializer)

    @extend_schema(
        operation_id="sports_events_post",
        summary="Add an event by hand",
        request=SportEventInputSerializer,
        responses={
            201: OpenApiResponse(SportEventSerializer, description="Added"),
            400: BadRequestResponse,
        },
    )
    def post(self, request):
        """Add a manual event."""
        event = services.add_event(**validated(SportEventInputSerializer, request))
        return Response(SportEventSerializer(event).data, status=HTTP.CREATED)


class AttendanceInputSerializer(serializers.Serializer):
    """What I did about an event."""

    status = serializers.ChoiceField(choices=Attendance.Status.choices)
    rating = serializers.DecimalField(
        max_digits=3, decimal_places=1, required=False, allow_null=True
    )
    note = serializers.CharField(required=False, allow_blank=True)
    moments = serializers.CharField(required=False, allow_blank=True)
    classic = serializers.BooleanField(required=False)


class FollowInputSerializer(serializers.Serializer):
    """A competition or team to follow."""

    kind = serializers.ChoiceField(choices=Follow.Kind.choices)
    name = serializers.CharField(max_length=120)
    sportsdb_id = serializers.RegexField(r"^\d{0,12}$", required=False, default="")


def _attendance(row):
    return {
        "event_id": row.event_id,
        "status": row.status,
        "rating": row.rating,
        "note": row.note,
        "moments": row.moments,
        "classic": row.classic,
    }


def _follow(row):
    return {
        "id": row.pk,
        "kind": row.kind,
        "name": row.name,
        "sportsdb_id": row.sportsdb_id,
    }


# /api/v1/sports/events/[event_id]/attendance/
class AttendanceView(Library):
    """My status for one event."""

    @doc("sports_attendance_get", "Get my attendance")
    def get(self, request, event_id):
        """Return my row for the event."""
        rows = Attendance.objects.filter(user=request.user)
        return Response(_attendance(found(rows, event_id=event_id)))

    @doc("sports_attendance_put", "Set my attendance", AttendanceInputSerializer)
    def put(self, request, event_id):
        """Set status, rating and notes."""
        event = found(Event.objects.all(), pk=event_id)
        data = validated(AttendanceInputSerializer, request)
        try:
            row = services.attend(request.user, event, **data)
        except ValueError as e:
            refuse(str(e))
        return Response(_attendance(row))

    @doc("sports_attendance_delete", "Remove my attendance", status=204)
    def delete(self, request, event_id):
        """Forget my row."""
        rows = Attendance.objects.filter(user=request.user)
        found(rows, event_id=event_id).delete()
        return no_content()


# /api/v1/sports/follows/
class FollowsView(Library):
    """Competitions and teams I follow."""

    @doc("sports_follows_get", "Get follows")
    def get(self, request):
        """List my follows."""
        rows = Follow.objects.filter(user=request.user).order_by("name", "id")
        return page(request, rows, _follow)

    @doc("sports_follows_post", "Follow", FollowInputSerializer, status=201)
    def post(self, request):
        """Follow a competition or team."""
        data = validated(FollowInputSerializer, request)
        row, _ = Follow.objects.update_or_create(
            user=request.user,
            kind=data["kind"],
            name=data["name"],
            defaults={"sportsdb_id": data["sportsdb_id"]},
        )
        if row.sportsdb_id:
            tasks.sync_fixtures.delay()
        return Response(_follow(row), status=HTTP.CREATED)


# /api/v1/sports/follows/[follow_id]/
class FollowDetailView(Library):
    """Stop following."""

    @doc("sports_follow_delete", "Unfollow", status=204)
    def delete(self, request, follow_id):
        """Remove one follow."""
        found(Follow.objects.filter(user=request.user), pk=follow_id).delete()
        return no_content()


FILE_IMPORTS = {
    "yamtrack": tasks_in.import_yamtrack,
    "hltb": tasks_in.import_hltb,
    "imdb": tasks_in.import_imdb,
    "goodreads": tasks_in.import_goodreads,
}
NAME_IMPORTS = {
    "mal": tasks_in.import_mal,
    "anilist": tasks_in.import_anilist,
    "kitsu": tasks_in.import_kitsu,
    "steam": tasks_in.import_steam,
}
# read at once, not queued
LEDGER_IMPORTS = {
    "vault": import_vault,
    "markdown": lambda user, data: {"applied": import_markdown(user, data)},
    "jsonl": lambda user, data: import_jsonl(user, data.decode().splitlines()),
}


class ImportInputSerializer(serializers.Serializer):
    """A file or an account name, depending on the source."""

    file = serializers.FileField(required=False)
    username = serializers.CharField(required=False, max_length=200)
    mode = serializers.ChoiceField(
        choices=["new", "overwrite"], required=False, default="new"
    )


# /api/v1/imports/[source]/
class ImportView(Library):
    """Bring data in."""

    @doc("imports_post", "Import from a file or account", ImportInputSerializer, 202)
    def post(self, request, source):
        """Queue a service import, or read a MediaLedger export at once."""
        if request.user.is_demo:
            refuse("Demo accounts are view-only.", HTTP.FORBIDDEN)
        data = validated(ImportInputSerializer, request)
        if source in NAME_IMPORTS:
            if not data.get("username"):
                refuse("username is required.")
            NAME_IMPORTS[source].delay(
                username=data["username"], user_id=request.user.id, mode=data["mode"]
            )
        elif source in FILE_IMPORTS or source in LEDGER_IMPORTS:
            if "file" not in data:
                refuse("file is required.")
            if source in LEDGER_IMPORTS:
                try:
                    result = LEDGER_IMPORTS[source](request.user, data["file"].read())
                except (ValueError, KeyError) as e:
                    refuse(f"Import stopped: {e}")
                return Response({"result": result})
            FILE_IMPORTS[source].delay(
                file=data["file"], user_id=request.user.id, mode=data["mode"]
            )
        else:
            refuse("Unknown source.", HTTP.NOT_FOUND)
        return Response({"queued": source}, status=HTTP.ACCEPTED)


# /api/v1/backup/
class BackupView(Library):
    """Run the configured backup jobs."""

    @doc("backup_post", "Run backups")
    def post(self, request):
        """Administrators only."""
        if not request.user.is_superuser:
            refuse("Only an administrator can run backups.", HTTP.FORBIDDEN)
        runs = [policy.run_job(job) for job in policy.load_jobs()]
        return Response(
            {"results": [{"job": r.job, "ok": r.ok, "detail": r.detail} for r in runs]}
        )


# /api/v1/plugins/
class PluginsView(LibraryView):
    """Installed plugins and what I allowed."""

    serializer_class = PluginSerializer

    @extend_schema(
        operation_id="plugins_get",
        summary="Get plugins",
        responses={200: PluginSerializer(many=True)},
    )
    def get(self, request):
        """List the installed plugins."""
        return Response(PluginSerializer(catalogue(request.user), many=True).data)


# /api/v1/exports/[name]/
class ExportView(LibraryView):
    """Download my data in another service's format."""

    serializer_class = None

    @extend_schema(
        operation_id="exports_get",
        summary="Export my data",
        parameters=[
            OpenApiParameter(
                name="name",
                location=OpenApiParameter.PATH,
                enum=list(EXPORTS),
                required=True,
            )
        ],
        responses={(200, "text/csv"): OpenApiTypes.STR, 404: NotFoundResponse},
    )
    def get(self, request, name):
        """Download one export."""
        if name not in EXPORTS:
            msg = "Unknown export."
            raise ApiError(msg, HTTP.NOT_FOUND)
        filename, content_type, build = EXPORTS[name]
        return HttpResponse(
            build(request.user),
            content_type=content_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
