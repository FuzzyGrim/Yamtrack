"""Events: matches, race sessions, concerts and plays. Not Works."""

# ruff: noqa: DJ008
from django.conf import settings
from django.db import models


class Event(models.Model):
    """One occurrence at a time and place, with optional participants and result."""

    class Type(models.TextChoices):
        """What sort of event."""

        MATCH = "match", "Match"
        RACE = "race", "Race session"
        CONCERT = "concert", "Concert"
        THEATRE = "theatre", "Theatre"

    type = models.CharField(max_length=10, choices=Type.choices, default=Type.MATCH)
    title = models.CharField(max_length=200)
    sport = models.CharField(max_length=40, blank=True, default="")
    competition = models.CharField(max_length=120, blank=True, default="")
    season = models.CharField(max_length=40, blank=True, default="")
    venue = models.CharField(max_length=200, blank=True, default="")
    starts_at = models.DateTimeField()
    participants = models.JSONField(default=list, blank=True)
    result = models.CharField(max_length=200, blank=True, default="")
    source = models.CharField(max_length=40, default="manual")
    source_ref = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        """Model options."""

        ordering = ["-starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_ref"],
                condition=~models.Q(source_ref=""),
                name="sports_event_idempotent",
            )
        ]

    def __str__(self):
        """Return the title."""
        return self.title


class Attendance(models.Model):
    """What one user did about one event."""

    class Status(models.TextChoices):
        """Plan, went, or watched elsewhere."""

        PLANNED = "planned", "Planned"
        ATTENDED = "attended", "Attended"
        WATCHED = "watched", "Watched"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="attendances"
    )
    status = models.CharField(max_length=10, choices=Status.choices)
    rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    note = models.TextField(blank=True, default="")
    moments = models.TextField(blank=True, default="")  # "12:34 goal", one a line
    classic = models.BooleanField(default=False)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "event"], name="sports_attendance_unique"
            )
        ]


class Follow(models.Model):
    """A competition or team whose fixtures one user wants."""

    class Kind(models.TextChoices):
        """What is followed."""

        COMPETITION = "competition", "Competition"
        TEAM = "team", "Team"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    name = models.CharField(max_length=120)
    sport = models.CharField(max_length=40, blank=True, default="")
    sportsdb_id = models.CharField(max_length=12, blank=True, default="")

    class Meta:
        """Model options."""

        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "kind", "name"], name="sports_follow_unique"
            )
        ]
