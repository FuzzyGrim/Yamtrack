"""Relations between works: typed edges with provenance, and franchises."""

# ruff: noqa: DJ008
from django.db import models
from django.db.models import F, Q


class Franchise(models.Model):
    """An explicit franchise node, with a Wikidata id when one exists."""

    name = models.TextField()
    wikidata_qid = models.CharField(max_length=20, blank=True, default="")

    def __str__(self):
        """Return the name."""
        return self.name


class Relation(models.Model):
    """A typed edge between two works."""

    class Type(models.TextChoices):
        """Relation types."""

        ADAPTATION = "adaptation", "Adaptation"
        SEQUEL = "sequel", "Sequel"
        PREQUEL = "prequel", "Prequel"
        SIDE_STORY = "side_story", "Side story"
        SPIN_OFF = "spin_off", "Spin-off"
        SUMMARY = "summary", "Summary"
        ALTERNATIVE = "alternative", "Alternative"
        SAME_UNIVERSE = "same_universe", "Same universe"
        PART_OF_SERIES = "part_of_series", "Part of series"
        CONTAINS = "contains", "Contains"
        SOUNDTRACK = "soundtrack", "Soundtrack"
        TIE_IN = "tie_in", "Tie-in"

    class Status(models.TextChoices):
        """Review state of an edge."""

        HARVESTED = "harvested", "Harvested"
        SUGGESTED = "suggested", "Suggested"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"

    from_work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="relations_out"
    )
    to_work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="relations_in"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    source = models.CharField(max_length=40, default="manual")
    confidence = models.FloatField(default=1.0)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ACCEPTED
    )
    canon = models.BooleanField(null=True, blank=True)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["from_work", "to_work", "type"], name="relations_edge_unique"
            ),
            models.CheckConstraint(
                condition=~Q(from_work=F("to_work")), name="relations_no_self_edge"
            ),
        ]


class FranchiseMembership(models.Model):
    """A work belongs to a franchise, with provenance."""

    franchise = models.ForeignKey(
        Franchise, on_delete=models.CASCADE, related_name="members"
    )
    work = models.ForeignKey(
        "catalog.Work", on_delete=models.CASCADE, related_name="franchises"
    )
    source = models.CharField(max_length=40, default="manual")

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["franchise", "work"], name="relations_membership_unique"
            ),
        ]
