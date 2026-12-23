"""Listening history, stats and top lists."""

from datetime import datetime, timedelta
from http import HTTPStatus as HTTP  # noqa: N814

from django.db.models import Count, Max, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from api.exceptions import ApiError
from api.helpers import paginate_data, parse_limit_offset
from api.schemas import BadRequestResponse, NotFoundResponse
from api.scopes import ListensView
from api.serializers_read import (
    HALF_STARS,
    HalfStarField,
    ListenSerializer,
    MusicStatsSerializer,
    PaginatedListensSerializer,
    PaginatedTopSerializer,
)
from app.statistics import get_date_range
from listens import editing, ingest, journal, live, lyrics, stats
from listens.models import Artist, Listen, ListenSource, Note, Release, Take, Track
from listens.pages_tools import _services
from listens.reactions import REACTIONS
from webapi.helpers import user_listens
from webapi.params import in_range
from webapi.serializers import LINKS, ranks, totals

from .common import Music, doc, found, no_content, page, refuse
from .pages import page_response, page_schema
from .works import validated

DATE_PARAMS = [
    OpenApiParameter(
        name=name,
        type=OpenApiTypes.DATE,
        location=OpenApiParameter.QUERY,
        description=f"Only listens {word} this date (YYYY-MM-DD).",
    )
    for name, word in (("start_date", "from"), ("end_date", "up to"))
]
TOP_KINDS = {
    "artists": (Artist, "name"),
    "albums": (Release, "title"),
    "tracks": (Track, "title"),
}
LISTENS_OF = {Artist: "song__artists", Release: "song__release", Track: "song"}
TAKE_FIELDS = {"artist": "artist", "album": "release", "song": "track"}


def _listens(request):
    """Return the user's listens within the requested dates."""
    try:
        start, end = get_date_range(
            request.GET.get("start_date"),
            request.GET.get("end_date"),
        )
    except ValueError:
        msg = "Invalid date format."
        raise ApiError(msg, HTTP.BAD_REQUEST) from None
    return in_range(user_listens(request.user), start, end)


class ListenInputSerializer(serializers.Serializer):
    """A listen to add."""

    artist = serializers.CharField(max_length=500)
    track = serializers.CharField(max_length=500)
    release = serializers.CharField(max_length=500, required=False, default="")
    listened_at = serializers.DateTimeField(required=False)
    track_ms = serializers.IntegerField(required=False, min_value=1, max_value=10**8)


class ListenEditSerializer(serializers.Serializer):
    """What can change on a listen."""

    listened_at = serializers.DateTimeField(required=False)
    release = serializers.CharField(max_length=500, required=False, allow_blank=True)


# /api/v1/listens/
class ListensListView(ListensView):
    """Listening history, newest first."""

    serializer_class = PaginatedListensSerializer
    write_scope = "listens:submit"

    @page_schema("listens_get", "Get listens", PaginatedListensSerializer, DATE_PARAMS)
    def get(self, request):
        """Retrieve the user's listens."""
        rows = _listens(request).order_by("-listened_at", "-id")
        return page_response(request, rows, ListenSerializer)

    @doc("listens_post", "Add a listen", ListenInputSerializer, status=201)
    def post(self, request):
        """Add one listen; the same artist, track and second is kept once."""
        data = validated(ListenInputSerializer, request)
        when = data.get("listened_at") or timezone.now()
        if when > timezone.now() + timedelta(days=1):
            refuse("The time is in the future.")
        ref = f"{request.user.pk}:{when.timestamp():.0f}"
        listen, created = ingest.record(
            request.user,
            "api",
            f"{ref}:{data['artist']}:{data['track']}".lower()[:200],
            when,
            artist=data["artist"],
            track=data["track"],
            release=data["release"],
            track_ms=data.get("track_ms"),
            client="api",
        )
        if listen.deleted_at:
            listen.deleted_at = None
            listen.save(update_fields=["deleted_at"])
        status = HTTP.CREATED if created else HTTP.OK
        return Response(ListenSerializer(listen).data, status=status)


# /api/v1/listens/[listen_id]/
class ListenDetailView(Music):
    """Change or delete one listen."""

    def _mine(self, request, listen_id):
        return found(
            Listen.objects.filter(user=request.user, deleted_at=None), pk=listen_id
        )

    @doc("listen_patch", "Edit a listen", ListenEditSerializer)
    def patch(self, request, listen_id):
        """Change the time or the release name."""
        listen = self._mine(request, listen_id)
        for name, value in validated(ListenEditSerializer, request).items():
            setattr(listen, name, value)
        listen.save()
        return Response(ListenSerializer(listen).data)

    @doc("listen_delete", "Delete a listen", status=204)
    def delete(self, request, listen_id):
        """Mark it deleted, so a re-import does not bring it back."""
        listen = self._mine(request, listen_id)
        listen.deleted_at = timezone.now()
        listen.save(update_fields=["deleted_at"])
        return no_content()


class MusicEditSerializer(serializers.Serializer):
    """One change to an artist, album or song."""

    add_alias = serializers.CharField(required=False)
    delete_alias = serializers.CharField(required=False)
    set_primary = serializers.CharField(required=False)
    merge_into = serializers.IntegerField(required=False)


def _detail(request, row):
    heard = Listen.objects.filter(
        user=request.user, deleted_at=None, **{LISTENS_OF[type(row)]: row}
    )
    span = stats.span(heard)
    take = row.takes.filter(user=request.user).first()
    return {
        "id": row.pk,
        "name": getattr(row, editing.shown_field(row)),
        "aliases": row.aliases,
        "mbid": row.mbid,
        "listens": heard.count(),
        "first_listen": span["first"],
        "last_listen": span["last"],
        "rating": (take.stars or None) if take else None,
        "take": take.text if take else "",
    }


# /api/v1/music/[artists|albums|tracks]/[id]/
class MusicDetailView(Music):
    """One artist, album or song."""

    def _row(self, request, kind, item_id):
        if kind not in TOP_KINDS:
            refuse("Use artists, albums or tracks.", HTTP.NOT_FOUND)
        return found(TOP_KINDS[kind][0].objects.filter(user=request.user), pk=item_id)

    @doc("music_detail_get", "Get an artist, album or song")
    def get(self, request, kind, item_id):
        """Names, listen counts and your take."""
        return Response(_detail(request, self._row(request, kind, item_id)))

    @doc("music_detail_patch", "Edit names or merge", MusicEditSerializer)
    def patch(self, request, kind, item_id):
        """Add, remove or promote a name, or merge into another of the same kind."""
        row = self._row(request, kind, item_id)
        data = validated(MusicEditSerializer, request)
        try:
            if "add_alias" in data:
                editing.add_alias(row, data["add_alias"])
            if "delete_alias" in data:
                editing.delete_alias(row, data["delete_alias"])
            if "set_primary" in data:
                editing.set_primary(row, data["set_primary"])
            if "merge_into" in data:
                target = self._row(request, kind, data["merge_into"])
                editing.merge(row, target)
                row = target
        except editing.EditError as e:
            refuse(str(e))
        return Response(_detail(request, row))


# /api/v1/music/stats/
class MusicStatsView(ListensView):
    """Headline listening numbers."""

    serializer_class = MusicStatsSerializer

    @extend_schema(
        operation_id="music_stats_get",
        summary="Get listening statistics",
        parameters=DATE_PARAMS,
        responses={
            200: OpenApiResponse(MusicStatsSerializer, description="OK"),
            400: BadRequestResponse,
        },
    )
    def get(self, request):
        """Retrieve counts and listening time."""
        rows = _listens(request)
        total = rows.aggregate(
            ms=Sum(Coalesce("song__duration_ms", "track_ms", 0)),
        )["ms"]
        counts = {
            kind: rows.filter(**{f"{link}__isnull": False})
            .values(link)
            .order_by()
            .distinct()
            .count()
            for kind, link in LINKS.items()
        }
        return Response(
            {
                "listen_count": rows.count(),
                "track_count": counts["tracks"],
                "album_count": counts["albums"],
                "artist_count": counts["artists"],
                "seconds_listened": (total or 0) // 1000,
            },
            status=HTTP.OK,
        )


# /api/v1/music/top/[kind]/
class MusicTopView(ListensView):
    """Most played artists, albums or tracks."""

    serializer_class = PaginatedTopSerializer

    @page_schema(
        "music_top_get",
        "Get the most played artists, albums or tracks",
        PaginatedTopSerializer,
        [
            OpenApiParameter(
                name="kind",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                enum=list(TOP_KINDS),
            ),
            *DATE_PARAMS,
        ],
        code_404=NotFoundResponse,
    )
    def get(self, request, kind):
        """Retrieve a top list; ties share a rank."""
        if kind not in TOP_KINDS:
            msg = "kind must be artists, albums or tracks."
            raise ApiError(msg, HTTP.NOT_FOUND)
        limit, offset = parse_limit_offset(request)
        counted = totals(_listens(request), kind)
        order = sorted(counted, key=lambda pk: (-counted[pk]["n"], pk))
        data = paginate_data(request, order, limit, offset)
        model, field = TOP_KINDS[kind]
        names = dict(
            model.objects.filter(pk__in=data["results"]).values_list("pk", field),
        )
        place = ranks(counted)
        data["results"] = [
            {
                "rank": place[pk],
                "id": pk,
                "name": names[pk],
                "listen_count": counted[pk]["n"],
                "seconds_listened": counted[pk]["ms"] // 1000,
            }
            for pk in data["results"]
        ]
        return Response(data, status=HTTP.OK)


class TakeInputSerializer(serializers.Serializer):
    """Your take on one artist, album or song; the rating is in stars."""

    kind = serializers.ChoiceField(choices=list(TAKE_FIELDS))
    id = serializers.IntegerField()
    rating = HalfStarField(required=False, allow_null=True, **HALF_STARS)
    text = serializers.CharField(required=False, allow_blank=True, max_length=20000)
    loved = serializers.BooleanField(required=False)
    tags = serializers.ListField(
        child=serializers.CharField(max_length=30), required=False, max_length=12
    )


class NoteInputSerializer(serializers.Serializer):
    """A reaction or note on a song."""

    track_id = serializers.IntegerField(required=False)
    reaction = serializers.ChoiceField(
        choices=[key for key, _ in REACTIONS], required=False, allow_blank=True
    )
    text = serializers.CharField(required=False, allow_blank=True, max_length=500)


def _take(take):
    return {
        "id": take.pk,
        "kind": take.kind,
        "subject_id": take.artist_id or take.release_id or take.track_id,
        "subject": getattr(take.subject, editing.shown_field(take.subject)),
        "rating": take.stars or None,
        "text": take.text,
        "loved": take.loved,
        "tags": take.tags,
        "updated_at": take.updated_at,
    }


def _note(note):
    return {
        "id": note.pk,
        "track_id": note.track_id,
        "track": note.track.title,
        "reaction": note.reaction,
        "text": note.text,
        "created_at": note.created_at,
    }


# /api/v1/music/takes/
class TakesView(Music):
    """Takes on artists, albums and songs."""

    @doc("music_takes_get", "Get takes")
    def get(self, request):
        """List my takes, newest first."""
        rows = (
            Take.objects.filter(user=request.user)
            .select_related("artist", "release", "track")
            .order_by("-updated_at", "-id")
        )
        return page(request, rows, _take)

    @doc("music_takes_put", "Save a take", TakeInputSerializer)
    def put(self, request):
        """Create or change the take on one subject."""
        data = validated(TakeInputSerializer, request)
        field = TAKE_FIELDS[data.pop("kind")]
        model = Take._meta.get_field(field).related_model
        subject = found(model.objects.filter(user=request.user), pk=data.pop("id"))
        if data.get("rating") is not None:
            data["rating"] *= 2  # stored out of ten
        take, _ = Take.objects.update_or_create(
            user=request.user, **{field: subject}, defaults=data
        )
        return Response(_take(take))


# /api/v1/music/takes/[take_id]/
class TakeDetailView(Music):
    """Remove a take."""

    @doc("music_take_delete", "Delete a take", status=204)
    def delete(self, request, take_id):
        """Delete one of my takes."""
        found(Take.objects.filter(user=request.user), pk=take_id).delete()
        return no_content()


# /api/v1/music/notes/
class NotesView(Music):
    """Notes on songs."""

    @doc("music_notes_get", "Get notes")
    def get(self, request):
        """List my notes, newest first."""
        rows = (
            Note.objects.filter(user=request.user)
            .select_related("track")
            .order_by("-created_at", "-id")
        )
        return page(request, rows, _note)

    @doc("music_notes_post", "Add a note", NoteInputSerializer, status=201)
    def post(self, request):
        """Add a note to a song."""
        data = validated(NoteInputSerializer, request)
        if not (data.get("reaction") or data.get("text")):
            refuse("Give a reaction or a text.")
        track = found(
            Track.objects.filter(user=request.user), pk=data.pop("track_id", None)
        )
        note = Note.objects.create(user=request.user, track=track, **data)
        return Response(_note(note), status=HTTP.CREATED)


# /api/v1/music/notes/[note_id]/
class NoteDetailView(Music):
    """Change or remove a note."""

    @doc("music_note_patch", "Edit a note", NoteInputSerializer)
    def patch(self, request, note_id):
        """Change the reaction or text."""
        note = found(Note.objects.filter(user=request.user), pk=note_id)
        data = validated(NoteInputSerializer, request)
        note.reaction = data.get("reaction", note.reaction)
        note.text = data.get("text", note.text)
        if not (note.reaction or note.text):
            refuse("Give a reaction or a text.")
        note.save(update_fields=["reaction", "text"])
        return Response(_note(note))

    @doc("music_note_delete", "Delete a note", status=204)
    def delete(self, request, note_id):
        """Delete one of my notes."""
        found(Note.objects.filter(user=request.user), pk=note_id).delete()
        return no_content()


# /api/v1/now-playing/
class NowPlayingView(Music):
    """Music, video and games playing right now."""

    @doc("now_playing_get", "Get what is playing")
    def get(self, request):
        """List what is playing."""
        keep = ("kind", "title", "sub", "source", "via", "elapsed", "total", "playing")
        rows = [{k: i.get(k) for k in keep} for i in live.items(request.user)]
        return Response({"results": rows})


# /api/v1/music/tracks/[track_id]/lyrics/
class LyricsView(Music):
    """Lyrics from the music server."""

    @doc("music_lyrics_get", "Get lyrics")
    def get(self, request, track_id):
        """Return the lines, empty when the server has none."""
        track = found(Track.objects.filter(user=request.user), pk=track_id)
        try:
            lines = lyrics.fetch(track)
        except lyrics.UnreachableError:
            refuse("The music server did not answer.", HTTP.BAD_GATEWAY)
        return Response({"lines": lines})


# /api/v1/music/journal/[day]/
class MusicJournalView(Music):
    """One day of listening."""

    @doc("music_journal_get", "Get one day of listening")
    def get(self, request, day):
        """Count, albums and notes of a date (YYYY-MM-DD)."""
        try:
            date = parse_date(day)
        except ValueError:
            date = None
        if date is None:
            refuse("Use YYYY-MM-DD.")
        since = timezone.make_aware(datetime(date.year, date.month, date.day))  # noqa: DTZ001
        entries = journal.music_entries(request.user, since, since + timedelta(days=1))
        music = entries[0]["music"] if entries else {"count": 0, "albums": []}
        return Response(
            {
                "day": date,
                "count": music["count"],
                "albums": music["albums"],
                "notes": [_note(n) for n in music.get("notes", [])],
            }
        )


# /api/v1/music/rewind/[year]/
class RewindView(Music):
    """A year of listening."""

    @doc("music_rewind_get", "Get a year in review")
    def get(self, request, year):
        """Totals and top lists of one year."""
        if not 1 <= int(year) < 9999:  # noqa: PLR2004
            refuse("No such year.", HTTP.NOT_FOUND)
        rows = stats.listens(request.user, *stats.year_range(int(year)))
        return Response(
            {
                "year": int(year),
                "total": rows.count(),
                "hours": stats.hours(rows),
                "artists": stats.top_artists(rows, 10),
                "tracks": stats.top_tracks(rows, 10),
                "releases": stats.top_releases(rows, 10),
                "months": stats.per_month(rows),
            }
        )


# /api/v1/music/connections/
class ConnectionsView(Music):
    """Where listens come from."""

    @doc("music_connections_get", "Get connections")
    def get(self, request):
        """Return what each source has sent, and which services are set up."""
        sources = list(
            ListenSource.objects.filter(listen__user=request.user)
            .values("source")
            .annotate(n=Count("id"), last=Max("listen__listened_at"))
            .order_by("-last")
        )
        return Response(
            {
                "sources": sources,
                "services": _services(sources, live.items(request.user)),
            }
        )
