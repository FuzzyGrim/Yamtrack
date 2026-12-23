"""Personal layer: Experience (what you did), Opinion (what you think), Progress."""

# ruff: noqa: DJ008
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


def _exactly_one_subject(name):
    return models.CheckConstraint(
        condition=(
            Q(work__isnull=False, edition__isnull=True, part__isnull=True)
            | Q(work__isnull=True, edition__isnull=False, part__isnull=True)
            | Q(work__isnull=True, edition__isnull=True, part__isnull=False)
        ),
        name=name,
    )


class Experience(models.Model):
    """One watch, play or read. Append-oriented: corrections supersede, never edit."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="experiences",
    )
    edition = models.ForeignKey(
        "catalog.Edition",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="experiences",
    )
    part = models.ForeignKey(
        "catalog.Part",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="experiences",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    amount = models.PositiveIntegerField(null=True, blank=True)
    amount_unit = models.CharField(max_length=16, blank=True, default="")
    context = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=40, default="manual")
    source_ref = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    superseded_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="supersedes",
    )

    class Meta:
        """Model options."""

        ordering = ["-ended_at", "-created_at"]
        constraints = [
            _exactly_one_subject("ledger_experience_one_subject"),
            models.UniqueConstraint(
                fields=["user", "source", "source_ref"],
                condition=~Q(source_ref=""),
                name="ledger_experience_idempotent",
            ),
        ]

    @property
    def subject(self):
        """Return whichever subject is set."""
        return self.part or self.edition or self.work


class Opinion(models.Model):
    """A rating and review. Standing (no experience) or attached to one Experience."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="opinions",
    )
    edition = models.ForeignKey(
        "catalog.Edition",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="opinions",
    )
    part = models.ForeignKey(
        "catalog.Part",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="opinions",
    )
    experience = models.ForeignKey(
        Experience,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="opinions",
    )
    rating = models.DecimalField(
        max_digits=2,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.5), MaxValueValidator(5)],
    )
    review_md = models.TextField(blank=True, default="")
    spoiler = models.BooleanField(default=False)
    # A standing opinion follows the latest viewing rating until set by hand.
    follows_latest = models.BooleanField(default=True)
    liked = models.BooleanField(default=False)
    tags = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Model options."""

        constraints = [
            _exactly_one_subject("ledger_opinion_one_subject"),
            models.CheckConstraint(
                condition=Q(rating__isnull=True) | Q(rating__gte=0.5, rating__lte=5),
                name="ledger_opinion_rating_range",
            ),
            models.UniqueConstraint(
                fields=["user", "work"],
                condition=Q(experience__isnull=True, work__isnull=False),
                name="ledger_standing_opinion_work",
            ),
            models.UniqueConstraint(
                fields=["user", "edition"],
                condition=Q(experience__isnull=True, edition__isnull=False),
                name="ledger_standing_opinion_edition",
            ),
            models.UniqueConstraint(
                fields=["user", "part"],
                condition=Q(experience__isnull=True, part__isnull=False),
                name="ledger_standing_opinion_part",
            ),
        ]


class Progress(models.Model):
    """Current state of a user's relationship with a work, per mode."""

    class Status(models.TextChoices):
        """Status vocabulary shared with Yamtrack."""

        PLANNING = "Planning", "Planning"
        IN_PROGRESS = "In progress", "In progress"
        COMPLETED = "Completed", "Completed"
        PAUSED = "Paused", "Paused"
        DROPPED = "Dropped", "Dropped"
        BACKLOG = "Backlog", "Backlog"
        WISHLIST = "Wishlist", "Wishlist"
        OWNED = "Owned", "Owned, not planned"
        AVAILABLE = "Available", "Available, not planned"
        ENDLESS = "Endless", "Endless"
        ACTIVE = "Active", "Active"
        LAPSED = "Lapsed", "Lapsed"
        RETIRED = "Retired", "Retired"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="progress"
    )
    mode = models.CharField(max_length=24, default="default")
    status = models.CharField(max_length=16, choices=Status.choices)
    amount = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "work", "mode"], name="ledger_progress_unique"
            ),
        ]


class Plan(models.Model):
    """A previewed bulk edit that can be applied once and undone once."""

    class State(models.TextChoices):
        """Where the plan is in its life."""

        PLANNED = "planned", "Planned"
        APPLIED = "applied", "Applied"
        UNDONE = "undone", "Undone"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    selector = models.TextField(blank=True, default="")
    assignments = models.JSONField(default=dict)
    changes = models.JSONField(default=list)
    state = models.CharField(max_length=8, choices=State.choices, default=State.PLANNED)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(auto_now=True)


class BackupRun(models.Model):
    """One backup job run: where it went, how big, whether the restore test passed."""

    job = models.CharField(max_length=60)
    path = models.TextField(blank=True, default="")
    size = models.BigIntegerField(default=0)
    seconds = models.FloatField(default=0)
    ok = models.BooleanField(default=False)
    verified = models.BooleanField(default=False)
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Newest first."""

        ordering = ["-created_at"]


class SavedView(models.Model):
    """A named set of list filters: the address of a list page."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    media_type = models.CharField(max_length=10)
    name = models.CharField(max_length=60)
    url = models.TextField()

    class Meta:
        """Model options."""

        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "media_type", "name"], name="ledger_savedview_unique"
            )
        ]

    def __str__(self):
        """Return the name."""
        return self.name


class Fit(models.Model):
    """How long a work takes and what mood it suits, as you judge it."""

    MOODS = ("relaxing", "cozy", "funny", "tense", "sad", "epic", "thoughtful")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="fits"
    )
    minutes = models.PositiveIntegerField(null=True, blank=True)
    moods = models.JSONField(default=list, blank=True)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(fields=["user", "work"], name="ledger_fit_unique"),
        ]
