"""Serializers of the listens, library and relation read endpoints."""

from decimal import Decimal

from rest_framework import serializers

from catalog.models import Work
from listens.models import Listen
from ownership.models import Availability, Entitlement, Possession
from relations.models import Franchise, Relation
from sports.models import Event

from .serializers import PaginationSerializer


class WorkSummarySerializer(serializers.ModelSerializer):
    """A work, as much as is needed to show it."""

    image = serializers.CharField(source="cover")

    class Meta:
        """Model options."""

        model = Work
        fields = ["id", "kind", "title", "first_release_date", "image"]


class ListenSerializer(serializers.ModelSerializer):
    """One listen."""

    class Meta:
        """Model options."""

        model = Listen
        fields = [
            "id",
            "listened_at",
            "artist",
            "track",
            "release",
            "recording_mbid",
            "track_ms",
            "played_ms",
            "client",
        ]


class MusicStatsSerializer(serializers.Serializer):
    """Headline listening numbers."""

    listen_count = serializers.IntegerField()
    track_count = serializers.IntegerField()
    album_count = serializers.IntegerField()
    artist_count = serializers.IntegerField()
    seconds_listened = serializers.IntegerField()


class TopEntrySerializer(serializers.Serializer):
    """One artist, album or track of a top list."""

    rank = serializers.IntegerField()
    id = serializers.IntegerField()
    name = serializers.CharField()
    listen_count = serializers.IntegerField()
    seconds_listened = serializers.IntegerField()


class EntitlementSerializer(serializers.ModelSerializer):
    """A right to access a work."""

    work = WorkSummarySerializer()

    class Meta:
        """Model options."""

        model = Entitlement
        fields = [
            "id",
            "work",
            "store",
            "account",
            "kind",
            "status",
            "acquired_on",
            "price",
            "currency",
            "source",
            "notes",
            "hidden",
            "leaves_on",
        ]


class EntitlementInputSerializer(serializers.ModelSerializer):
    """A right to access to add or change."""

    work_id = serializers.IntegerField(required=False)

    class Meta:
        """Model options."""

        model = Entitlement
        fields = [
            "work_id",
            "store",
            "account",
            "kind",
            "status",
            "acquired_on",
            "price",
            "currency",
            "notes",
            "hidden",
            "leaves_on",
        ]


class PossessionSerializer(serializers.ModelSerializer):
    """A physical copy or local file."""

    work = WorkSummarySerializer()

    class Meta:
        """Model options."""

        model = Possession
        fields = [
            "id",
            "work",
            "form",
            "location",
            "condition",
            "barcode",
            "acquired_on",
            "price",
            "currency",
            "notes",
            "disposed_on",
        ]


class AvailabilitySerializer(serializers.ModelSerializer):
    """A work seen on a server or service."""

    work = WorkSummarySerializer()

    class Meta:
        """Model options."""

        model = Availability
        fields = ["id", "work", "system", "system_item_id", "last_seen"]


class WorkRelationSerializer(serializers.ModelSerializer):
    """A relation seen from one of its two works; `work` is the other one."""

    direction = serializers.ChoiceField(choices=["out", "in"])
    work = WorkSummarySerializer()

    class Meta:
        """Model options."""

        model = Relation
        fields = [
            "id",
            "type",
            "direction",
            "status",
            "canon",
            "source",
            "confidence",
            "work",
        ]


class FranchiseSerializer(serializers.ModelSerializer):
    """A franchise or series."""

    class Meta:
        """Model options."""

        model = Franchise
        fields = ["id", "name", "kind", "parent", "wikidata_qid"]


class FranchiseDetailSerializer(FranchiseSerializer):
    """A franchise with its direct children and works."""

    children = FranchiseSerializer(many=True)
    works = WorkSummarySerializer(many=True)

    class Meta(FranchiseSerializer.Meta):
        """Model options."""

        fields = [*FranchiseSerializer.Meta.fields, "children", "works"]


HALF_STARS = {
    "max_digits": 2,
    "decimal_places": 1,
    "min_value": Decimal("0.5"),
    "max_value": Decimal(5),
}


class HalfStarField(serializers.DecimalField):
    """A rating from 0.5 to 5 in half steps."""

    def to_internal_value(self, data):
        """Refuse anything between half stars."""
        value = super().to_internal_value(data)
        if value * 2 % 1:
            msg = "Rating must be in half steps."
            raise serializers.ValidationError(msg)
        return value


class ExternalIdSerializer(serializers.Serializer):
    """An id of the work at a provider."""

    namespace = serializers.CharField()
    value = serializers.CharField()


class MyProgressSerializer(serializers.Serializer):
    """Where I stand with a work in one mode."""

    mode = serializers.CharField()
    status = serializers.CharField()


class WorkDetailSerializer(WorkSummarySerializer):
    """A work with its ids and my state."""

    external_ids = ExternalIdSerializer(source="ids", many=True)
    progress = MyProgressSerializer(source="progress_rows", many=True)
    rating = serializers.DecimalField(
        source="my_rating", max_digits=3, decimal_places=1, allow_null=True
    )
    wanted = serializers.BooleanField()

    class Meta(WorkSummarySerializer.Meta):
        """Model options."""

        fields = [
            *WorkSummarySerializer.Meta.fields,
            "original_title",
            "facets",
            "external_ids",
            "progress",
            "rating",
            "wanted",
        ]


class LogSerializer(serializers.Serializer):
    """One viewing, play or read to add."""

    when = serializers.DateTimeField(required=False)
    rating = HalfStarField(required=False, **HALF_STARS)
    review = serializers.CharField(required=False, allow_blank=True)
    spoiler = serializers.BooleanField(required=False)


class RatingSerializer(serializers.Serializer):
    """My overall rating and review."""

    rating = HalfStarField(allow_null=True, **HALF_STARS)
    review = serializers.CharField(required=False, allow_blank=True)
    spoiler = serializers.BooleanField(required=False)


class DiaryEntrySerializer(serializers.Serializer):
    """One dated entry."""

    id = serializers.UUIDField()
    date = serializers.DateTimeField(source="ended_at")
    work = WorkSummarySerializer()
    rating = serializers.DecimalField(
        source="opinion.rating",
        max_digits=3,
        decimal_places=1,
        allow_null=True,
        default=None,
    )
    review = serializers.CharField(source="opinion.review_md", default="")
    spoiler = serializers.BooleanField(source="opinion.spoiler", default=False)


class WantSerializer(serializers.Serializer):
    """One open want."""

    work = WorkSummarySerializer()
    note = serializers.CharField()
    priority = serializers.IntegerField()
    planned_for = serializers.DateField(allow_null=True)


class WantInputSerializer(serializers.Serializer):
    """A want to add."""

    work_id = serializers.IntegerField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)
    priority = serializers.IntegerField(required=False, min_value=0, max_value=3)
    planned_for = serializers.DateField(required=False, allow_null=True)


class PossessionInputSerializer(serializers.ModelSerializer):
    """A copy to add or change."""

    work_id = serializers.IntegerField(required=False)

    class Meta:
        """Model options."""

        model = Possession
        fields = [
            "work_id",
            "form",
            "location",
            "condition",
            "barcode",
            "acquired_on",
            "price",
            "currency",
            "notes",
            "disposed_on",
        ]


class VideoSerializer(serializers.Serializer):
    """One video on my list."""

    work = WorkSummarySerializer()
    status = serializers.CharField()
    channel = serializers.CharField(allow_blank=True)
    playlist = serializers.CharField(allow_blank=True)


class SportEventSerializer(serializers.ModelSerializer):
    """One event."""

    class Meta:
        """Model options."""

        model = Event
        fields = [
            "id",
            "type",
            "title",
            "competition",
            "season",
            "venue",
            "starts_at",
            "participants",
            "result",
            "source",
        ]


class SportEventInputSerializer(serializers.ModelSerializer):
    """An event to add by hand."""

    participants = serializers.ListField(
        child=serializers.CharField(max_length=120), required=False
    )

    class Meta:
        """Model options."""

        model = Event
        fields = [
            "type",
            "title",
            "competition",
            "season",
            "venue",
            "starts_at",
            "participants",
            "result",
        ]


class PluginSerializer(serializers.Serializer):
    """One installed plugin."""

    id = serializers.CharField()
    version = serializers.CharField(required=False)
    error = serializers.CharField(required=False)
    network = serializers.ListField(child=serializers.CharField(), required=False)
    credentials = serializers.ListField(child=serializers.CharField(), required=False)
    approved = serializers.BooleanField(required=False)
    signed = serializers.BooleanField(required=False)


def _page_of(name, child):
    """Build the paginated response serializer of a list endpoint."""
    return type(
        name,
        (serializers.Serializer,),
        {"pagination": PaginationSerializer(), "results": child(many=True)},
    )


PaginatedWorksSerializer = _page_of("PaginatedWorks", WorkSummarySerializer)
PaginatedDiarySerializer = _page_of("PaginatedDiary", DiaryEntrySerializer)
PaginatedWantsSerializer = _page_of("PaginatedWants", WantSerializer)
PaginatedVideosSerializer = _page_of("PaginatedVideos", VideoSerializer)
PaginatedSportEventsSerializer = _page_of("PaginatedSportEvents", SportEventSerializer)
PaginatedListensSerializer = _page_of("PaginatedListens", ListenSerializer)
PaginatedTopSerializer = _page_of("PaginatedTop", TopEntrySerializer)
PaginatedEntitlementsSerializer = _page_of(
    "PaginatedEntitlements", EntitlementSerializer
)
PaginatedPossessionsSerializer = _page_of("PaginatedPossessions", PossessionSerializer)
PaginatedAvailabilitySerializer = _page_of(
    "PaginatedAvailability", AvailabilitySerializer
)
PaginatedRelationsSerializer = _page_of("PaginatedRelations", WorkRelationSerializer)
PaginatedFranchisesSerializer = _page_of("PaginatedFranchises", FranchiseSerializer)
