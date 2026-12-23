"""Works, logging, diary, wants and the to-do views."""

from http import HTTPStatus as HTTP  # noqa: N814

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from api.exceptions import ApiError
from api.schemas import BadRequestResponse, NotFoundResponse, list_path_param
from api.scopes import LibraryView
from api.serializers_read import (
    DiaryEntrySerializer,
    LogSerializer,
    PaginatedDiarySerializer,
    PaginatedPossessionsSerializer,
    PaginatedVideosSerializer,
    PaginatedWantsSerializer,
    PaginatedWorksSerializer,
    PossessionSerializer,
    RatingSerializer,
    VideoSerializer,
    WantInputSerializer,
    WantSerializer,
    WorkDetailSerializer,
    WorkSummarySerializer,
)
from app import activity, history_processor, statistics
from app.models import GameRecord, Item, MediaTypes
from catalog import art, merge
from catalog.models import Kind, Work
from gameplay import achievements
from gameplay.models import Achievement, GameIdentity, PlayMode, RankSnapshot, Run
from ledger import diary, queues, services
from ledger.models import Experience, Opinion, Progress
from social import wants

from .common import Library, doc, found, no_content, page, refuse
from .pages import page_response, page_schema

WORK_ID = list_path_param("work_id", "The ID of the work.")


def get_work(work_id):
    """Return the work or raise a 404."""
    work = Work.objects.filter(pk=work_id).select_related("item").first()
    if work is None:
        msg = "Work not found."
        raise ApiError(msg, HTTP.NOT_FOUND)
    return work


def validated(serializer, request):
    """Return the validated body; a bad one is a 400."""
    body = serializer(data=request.data)
    body.is_valid(raise_exception=True)
    return body.validated_data


# /api/v1/works/
class WorksView(LibraryView):
    """The catalog of works."""

    serializer_class = PaginatedWorksSerializer

    @page_schema(
        "works_get",
        "Search works",
        PaginatedWorksSerializer,
        [
            OpenApiParameter(name="q", location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name="kind", location=OpenApiParameter.QUERY, enum=Kind.values
            ),
        ],
    )
    def get(self, request):
        """List works by title, optionally filtered."""
        rows = Work.objects.select_related("item").order_by("title", "id")
        if q := request.GET.get("q", "").strip():
            rows = rows.filter(title__icontains=q)
        if kind := request.GET.get("kind"):
            rows = rows.filter(kind=kind)
        return page_response(request, rows, WorkSummarySerializer)


# /api/v1/works/[work_id]/
class WorkDetailView(LibraryView):
    """One work with its ids and my state."""

    serializer_class = WorkDetailSerializer

    @extend_schema(
        operation_id="work_detail_get",
        summary="Get a work",
        parameters=[WORK_ID],
        responses={200: WorkDetailSerializer, 404: NotFoundResponse},
    )
    def get(self, request, work_id):
        """Retrieve a work."""
        work = get_work(work_id)
        work.ids = work.external_ids.all()
        work.progress_rows = Progress.objects.filter(user=request.user, work=work)
        work.my_rating = (
            Opinion.objects.filter(user=request.user, work=work, experience=None)
            .values_list("rating", flat=True)
            .first()
        )
        work.wanted = wants.is_wanted(request.user, work)
        return Response(WorkDetailSerializer(work).data)


# /api/v1/works/[work_id]/log/
class WorkLogView(LibraryView):
    """Log a viewing, play or read."""

    serializer_class = LogSerializer

    @extend_schema(
        operation_id="work_log_post",
        summary="Log a work",
        parameters=[WORK_ID],
        request=LogSerializer,
        responses={
            201: OpenApiResponse(DiaryEntrySerializer, description="Logged"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(self, request, work_id):
        """Add one diary entry."""
        work = get_work(work_id)
        data = validated(LogSerializer, request)
        entry = services.log_experience(
            request.user,
            work,
            when=data.get("when"),
            rating=data.get("rating"),
            review=data.get("review", ""),
            spoiler=data.get("spoiler", False),
        )
        entry.opinion = entry.opinions.first()
        return Response(DiaryEntrySerializer(entry).data, status=HTTP.CREATED)


# /api/v1/works/[work_id]/rating/
class WorkRatingView(LibraryView):
    """My overall rating of a work."""

    serializer_class = RatingSerializer

    @extend_schema(
        operation_id="work_rating_put",
        summary="Rate a work",
        parameters=[WORK_ID],
        request=RatingSerializer,
        responses={
            200: RatingSerializer,
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def put(self, request, work_id):
        """Set the overall rating (null clears it) and review."""
        work = get_work(work_id)
        data = validated(RatingSerializer, request)
        old = Opinion.objects.filter(
            user=request.user, work=work, experience=None
        ).first()
        row = services.set_standing(
            request.user,
            work,
            data["rating"],
            # leaving the review out keeps the stored one
            data.get("review", old.review_md if old else ""),
            spoiler=data.get("spoiler", old.spoiler if old else False),
        )
        return Response(
            RatingSerializer(
                {
                    "rating": row.rating,
                    "review": row.review_md,
                    "spoiler": row.spoiler,
                }
            ).data
        )


# /api/v1/diary/
class DiaryView(LibraryView):
    """Dated entries, newest first."""

    serializer_class = PaginatedDiarySerializer

    @page_schema("diary_get", "Get the diary", PaginatedDiarySerializer)
    def get(self, request):
        """List my dated entries."""
        rows = (
            Experience.objects.filter(
                user=request.user,
                revoked_at=None,
                superseded_by=None,
                work__isnull=False,
                ended_at__isnull=False,
            )
            .select_related("work__item")
            .prefetch_related("opinions")
            .order_by("-ended_at", "-id")
        )

        def serialize(page, *, many):
            for row in page:
                row.opinion = next(iter(row.opinions.all()), None)
            return DiaryEntrySerializer(page, many=many)

        return page_response(request, rows, serialize)


# /api/v1/wants/
class WantsView(LibraryView):
    """What I mean to get to."""

    serializer_class = PaginatedWantsSerializer

    @page_schema("wants_get", "Get wants", PaginatedWantsSerializer)
    def get(self, request):
        """List my open wants."""
        rows = wants.wanted(request.user).order_by("-priority", "id")
        return page_response(request, rows, WantSerializer)

    @extend_schema(
        operation_id="wants_post",
        summary="Add a want",
        request=WantInputSerializer,
        responses={
            201: OpenApiResponse(WantSerializer, description="Added"),
            200: OpenApiResponse(WantSerializer, description="Already wanted"),
            400: BadRequestResponse,
            404: NotFoundResponse,
        },
    )
    def post(self, request):
        """Put a work on the wants; repeating changes nothing."""
        data = validated(WantInputSerializer, request)
        item, made = wants.add_want(
            request.user,
            get_work(data["work_id"]),
            note=data.get("note", ""),
            priority=data.get("priority", 0),
            planned_for=data.get("planned_for"),
        )
        status = HTTP.CREATED if made else HTTP.OK
        return Response(WantSerializer(item).data, status=status)


# /api/v1/wants/[work_id]/
class WantDetailView(LibraryView):
    """Drop one want."""

    serializer_class = WantSerializer

    @extend_schema(
        operation_id="want_delete",
        summary="Remove a want",
        parameters=[WORK_ID],
        responses={204: None, 404: NotFoundResponse},
    )
    def delete(self, request, work_id):
        """Remove the work from my wants."""
        if not wants.remove_want(request.user, get_work(work_id)):
            msg = "Not on your wants."
            raise ApiError(msg, HTTP.NOT_FOUND)
        return Response(status=HTTP.NO_CONTENT)


# /api/v1/rip-queue/
class RipQueueView(LibraryView):
    """Discs I own that are on no server."""

    serializer_class = PaginatedPossessionsSerializer

    @page_schema("rip_queue_get", "Get the rip queue", PaginatedPossessionsSerializer)
    def get(self, request):
        """List the rip queue."""
        return page_response(
            request, queues.rip_queue(request.user), PossessionSerializer
        )


# /api/v1/catch-up/
class CatchUpView(LibraryView):
    """New releases in franchises I follow."""

    serializer_class = PaginatedWorksSerializer

    @page_schema("catch_up_get", "Get the catch-up list", PaginatedWorksSerializer)
    def get(self, request):
        """List the catch-up works."""
        return page_response(
            request, queues.catch_up(request.user), WorkSummarySerializer
        )


# /api/v1/videos/
class VideosView(LibraryView):
    """My videos with channel and playlist."""

    serializer_class = PaginatedVideosSerializer

    @page_schema("videos_get", "Get videos", PaginatedVideosSerializer)
    def get(self, request):
        """List my videos."""
        return page_response(request, diary.videos(request.user), VideoSerializer)


# /api/v1/duplicates/
class DuplicatesView(LibraryView):
    """Works that look like the same thing."""

    serializer_class = None

    @extend_schema(
        operation_id="duplicates_get",
        summary="Get likely duplicate works",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):  # noqa: ARG002
        """Return groups that share a kind and a title."""
        groups = [
            [{"id": w.pk, "title": w.title, "kind": w.kind} for w in group]
            for group in merge.find_duplicates()
        ]
        return Response({"results": groups})


# /api/v1/journal/
class JournalView(LibraryView):
    """The tracking activity feed, newest first."""

    serializer_class = None

    @extend_schema(
        operation_id="journal_get",
        summary="Get the journal",
        parameters=[
            OpenApiParameter(name=name, location=OpenApiParameter.QUERY)
            for name in (
                "start-date",
                "end-date",
                "cursor_date",
                "cursor_type",
                "cursor_id",
            )
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        """One page; pass `next` back as query parameters for the following one."""
        start, end = statistics.parse_activity_date_range(request)
        entries, rows, has_next = activity.feed(
            request.user,
            start,
            end,
            cursor=history_processor.parse_journal_cursor(request),
        )
        results = [
            {
                "date": e["date"],
                "kind": e.get("kind"),
                "media_type": e.get("media_type"),
                "title": getattr(e.get("item"), "title", None) or e.get("title"),
                "listens": (e.get("music") or {}).get("count"),
            }
            for e in entries
        ]
        following = None
        if has_next and rows:
            date, media_type, row_id = rows[-1]
            following = {
                "cursor_date": date.isoformat(),
                "cursor_type": media_type,
                "cursor_id": row_id,
            }
        return Response({"results": results, "next": following})


def _game(work_id):
    return found(Work.objects.filter(kind=Kind.GAME), pk=work_id)


def _run(run):
    return {
        "id": run.pk,
        "label": run.label,
        "started_on": run.started_on,
        "ended_on": run.ended_on,
        "hours": run.hours,
        "outcome": run.outcome,
        "note": run.note,
        "source": run.source,
    }


class RunInputSerializer(serializers.Serializer):
    """One playthrough."""

    label = serializers.CharField(max_length=120, required=False)
    started_on = serializers.DateField(required=False, allow_null=True)
    ended_on = serializers.DateField(required=False, allow_null=True)
    hours = serializers.DecimalField(
        max_digits=8, decimal_places=1, required=False, allow_null=True
    )
    outcome = serializers.CharField(max_length=40, required=False)
    note = serializers.CharField(required=False, allow_blank=True)


# /api/v1/works/[work_id]/runs/
class RunsView(Library):
    """Playthroughs, modes, ranks and achievements of a game."""

    @doc("work_runs_get", "Get my game data")
    def get(self, request, work_id):
        """Return everything tracked for the game."""
        work = _game(work_id)
        where = {"user": request.user, "work": work}
        ranks = RankSnapshot.objects.filter(
            identity__user=request.user, identity__work=work
        ).select_related("identity")
        modes = PlayMode.objects.filter(**where)
        unlocked = Achievement.objects.filter(**where).order_by("name")
        return Response(
            {
                "runs": [_run(r) for r in Run.objects.filter(**where).order_by("id")],
                "modes": list(modes.values("kind", "status", "completion")),
                "ranks": list(
                    ranks.order_by("taken_on", "id").values(
                        "identity__handle", "label", "rank", "season", "taken_on"
                    )
                ),
                "achievements": list(
                    unlocked.values("name", "points", "rarity", "unlocked_at")
                ),
            }
        )

    @doc("work_runs_post", "Add a playthrough", RunInputSerializer, status=201)
    def post(self, request, work_id):
        """Add a run by hand."""
        work = _game(work_id)
        data = validated(RunInputSerializer, request)
        run = Run.objects.create(user=request.user, work=work, **data)
        return Response(_run(run), status=HTTP.CREATED)


class ModeInputSerializer(serializers.Serializer):
    """The status of one play mode."""

    kind = serializers.CharField(max_length=10)
    status = serializers.CharField(max_length=20)
    completion = serializers.ChoiceField(
        choices=PlayMode.Completion.choices,
        required=False,
        default="",
        allow_blank=True,
    )


class RankInputSerializer(serializers.Serializer):
    """A rank on one day."""

    handle = serializers.CharField(max_length=120)
    platform = serializers.CharField(max_length=40, required=False, default="")
    label = serializers.CharField(max_length=60, required=False, default="Rank")
    rank = serializers.IntegerField()
    season = serializers.CharField(max_length=40, required=False, default="")
    taken_on = serializers.DateField(required=False)


class TrackerInputSerializer(serializers.Serializer):
    """Where to fetch achievements from."""

    source = serializers.ChoiceField(choices=["steam", "retroachievements"])
    game_id = serializers.CharField(max_length=20)
    account = serializers.CharField(max_length=120)
    api_key = serializers.CharField(required=False, default="", write_only=True)


# /api/v1/works/[work_id]/modes/
class ModesView(Library):
    """Play mode status."""

    @doc("work_modes_put", "Set a play mode", ModeInputSerializer)
    def put(self, request, work_id):
        """Set one mode's status."""
        work = _game(work_id)
        data = validated(ModeInputSerializer, request)
        if data["status"] not in PlayMode.STATUSES.get(data["kind"], ()):
            refuse("Pick a status that fits that mode.")
        kind = data.pop("kind")
        PlayMode.objects.update_or_create(
            user=request.user, work=work, kind=kind, defaults=data
        )
        return Response({"kind": kind, **data})


# /api/v1/works/[work_id]/ranks/
class RanksView(Library):
    """Rank history."""

    @doc("work_ranks_post", "Add a rank", RankInputSerializer, status=201)
    def post(self, request, work_id):
        """Add an identity if new, and its rank on a day."""
        work = _game(work_id)
        data = validated(RankInputSerializer, request)
        identity, _ = GameIdentity.objects.get_or_create(
            user=request.user,
            work=work,
            platform=data["platform"],
            handle=data["handle"],
        )
        RankSnapshot.objects.update_or_create(
            identity=identity,
            label=data["label"],
            taken_on=data.get("taken_on") or timezone.localdate(),
            defaults={"rank": data["rank"], "season": data["season"]},
        )
        return Response({"rank": data["rank"]}, status=HTTP.CREATED)


# /api/v1/works/[work_id]/trackers/
class TrackersView(Library):
    """Fetch achievements from a service."""

    @doc("work_trackers_post", "Fetch achievements", TrackerInputSerializer)
    def post(self, request, work_id):
        """Fetch from Steam or RetroAchievements now."""
        work = _game(work_id)
        data = validated(TrackerInputSerializer, request)
        args = (request.user, work, data["game_id"], data["account"])
        try:
            if data["source"] == "steam":
                result = achievements.steam_achievements(*args)
            else:
                result = achievements.retro_achievements(*args, data["api_key"])
        except (ValueError, KeyError, TypeError, OSError) as e:
            refuse(f"Fetch stopped: {type(e).__name__}", HTTP.BAD_GATEWAY)
        return Response({"result": result})


# /api/v1/works/[work_id]/art/
class ArtView(Library):
    """Cover art."""

    @doc("work_art_post", "Fetch cover art")
    def post(self, request, work_id):
        """Fetch from SteamGridDB; an existing image is kept unless force is true."""
        work = _game(work_id)
        try:
            url = art.apply_art(work, force=bool(request.data.get("force")))
        except (ValueError, KeyError, OSError) as e:
            refuse(f"Art fetch stopped: {type(e).__name__}", HTTP.BAD_GATEWAY)
        return Response({"url": url})


class GameRecordInputSerializer(serializers.Serializer):
    """A block of data about one game; fields is a list of [name, value] pairs."""

    kind = serializers.ChoiceField(choices=GameRecord.Kind.choices, required=False)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    text = serializers.CharField(required=False, allow_blank=True)
    fields = serializers.ListField(
        child=serializers.ListField(
            child=serializers.CharField(allow_blank=True), min_length=2, max_length=2
        ),
        required=False,
    )
    happened_on = serializers.DateField(required=False, allow_null=True)


def _record(row):
    return {
        "id": row.pk,
        "kind": row.kind,
        "title": row.title,
        "text": row.text,
        "fields": row.fields,
        "happened_on": row.happened_on,
        "source": row.source,
    }


def _records(request, item_id):
    item = found(Item.objects.filter(media_type=MediaTypes.GAME.value), pk=item_id)
    return item, GameRecord.objects.filter(user=request.user, item=item)


# /api/v1/games/[item_id]/records/
class GameRecordsView(Library):
    """My data blocks on a game."""

    @doc("game_records_get", "Get game records")
    def get(self, request, item_id):
        """List them."""
        return page(request, _records(request, item_id)[1].order_by("id"), _record)

    @doc("game_records_post", "Add a game record", GameRecordInputSerializer, 201)
    def post(self, request, item_id):
        """Add one."""
        item = _records(request, item_id)[0]
        data = validated(GameRecordInputSerializer, request)
        row = GameRecord.objects.create(
            user=request.user, item=item, source="api", **data
        )
        return Response(_record(row), status=HTTP.CREATED)


# /api/v1/games/[item_id]/records/[record_id]/
class GameRecordDetailView(Library):
    """Change or remove one block."""

    @doc("game_record_patch", "Edit a game record", GameRecordInputSerializer)
    def patch(self, request, item_id, record_id):
        """Change the given fields."""
        row = found(_records(request, item_id)[1], pk=record_id)
        body = GameRecordInputSerializer(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        for name, value in body.validated_data.items():
            setattr(row, name, value)
        row.save()
        return Response(_record(row))

    @doc("game_record_delete", "Delete a game record", status=204)
    def delete(self, request, item_id, record_id):
        """Delete it."""
        found(_records(request, item_id)[1], pk=record_id).delete()
        return no_content()
