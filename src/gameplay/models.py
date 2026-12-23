"""Advanced game tracking, kept apart from the ledger's single status per title.

A game can be finished as a story and still be played live, so each play mode has
its own status. Completion (100 percent, platinum, mastery) is a separate flag.
"""

from django.conf import settings
from django.db import models


class PlayMode(models.Model):
    """One way a user plays one game, with its own status."""

    class Kind(models.TextChoices):
        """The three families of play."""

        STORY = "story", "Story"
        LIVE = "live", "Multiplayer or live service"
        ENDLESS = "endless", "Endless by design"

    class Completion(models.TextChoices):
        """Completion beyond the main status."""

        NONE = "", "None"
        HUNDRED = "100", "100 percent"
        PLATINUM = "platinum", "Platinum"
        MASTERY = "mastery", "Mastered"

    STATUSES = {
        "story": ("Not started", "Playing", "Paused", "Finished", "Dropped"),
        "live": ("Active", "Lapsed", "Retired"),
        "endless": ("Ongoing", "Retired"),
    }

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="play_modes"
    )
    kind = models.CharField(max_length=10, choices=Kind)
    status = models.CharField(max_length=20)
    completion = models.CharField(
        max_length=10, choices=Completion, blank=True, default=""
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """One row per user, game and kind."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "work", "kind"], name="gameplay_mode_unique"
            )
        ]

    def __str__(self):
        """Return kind and status."""
        return f"{self.get_kind_display()}: {self.status}"


class Run(models.Model):
    """One playthrough or session block, with an optional analyzer summary."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="runs"
    )
    label = models.CharField(max_length=120, blank=True, default="")
    started_on = models.DateField(null=True, blank=True)
    ended_on = models.DateField(null=True, blank=True)
    hours = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True)
    outcome = models.CharField(max_length=40, blank=True, default="")
    note = models.TextField(blank=True, default="")
    summary = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=40, blank=True, default="manual")
    source_ref = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        """Newest first; an import repeats safely through the source reference."""

        ordering = ["-started_on", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "source", "source_ref"],
                condition=~models.Q(source_ref=""),
                name="gameplay_run_source_unique",
            )
        ]

    def __str__(self):
        """Return the label or date."""
        return self.label or str(self.started_on or "Run")


class GameIdentity(models.Model):
    """Who you are in a game: handle, id, platform, region."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="identities"
    )
    platform = models.CharField(max_length=40, blank=True, default="")
    handle = models.CharField(max_length=120, blank=True, default="")
    player_id = models.CharField(max_length=120, blank=True, default="")
    region = models.CharField(max_length=40, blank=True, default="")
    url = models.URLField(blank=True, default="")

    class Meta:
        """One identity per handle and platform."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "work", "platform", "handle"],
                name="gameplay_identity_unique",
            )
        ]

    def __str__(self):
        """Return the handle and platform."""
        return f"{self.handle} ({self.platform})"


class RankSnapshot(models.Model):
    """A rank or level at a point in time, so the curve builds up."""

    identity = models.ForeignKey(
        GameIdentity, on_delete=models.CASCADE, related_name="snapshots"
    )
    taken_on = models.DateField()
    label = models.CharField(max_length=60, default="Rank")
    rank = models.IntegerField(null=True, blank=True)
    level = models.IntegerField(null=True, blank=True)
    season = models.CharField(max_length=40, blank=True, default="")
    value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    source = models.CharField(max_length=40, blank=True, default="manual")

    class Meta:
        """Newest first; one snapshot per identity, label and day."""

        ordering = ["-taken_on", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["identity", "label", "taken_on"], name="gameplay_rank_unique"
            )
        ]

    def __str__(self):
        """Return the label and rank."""
        return f"{self.label} {self.rank or self.level or ''}".strip()


class Achievement(models.Model):
    """One achievement, from any source, unlocked or not."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="achievements"
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    points = models.IntegerField(null=True, blank=True)
    rarity = models.FloatField(null=True, blank=True)
    unlocked_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=40, default="manual")
    source_ref = models.CharField(max_length=200, default="")
    image = models.URLField(max_length=500, blank=True, default="")

    class Meta:
        """Unlocked first; an import repeats safely."""

        ordering = ["-unlocked_at", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "work", "source", "source_ref"],
                name="gameplay_achievement_unique",
            )
        ]

    def __str__(self):
        """Return the name."""
        return self.name
