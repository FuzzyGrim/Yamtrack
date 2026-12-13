"""Shared catalog: Work, Edition, Part, ExternalId and field provenance."""

# ruff: noqa: DJ008
from django.db import models


class Kind(models.TextChoices):
    """Work kinds. Anime, audiobook, board game and similar are facets."""

    MOVIE = "movie", "Movie"
    SHOW = "show", "Show"
    GAME = "game", "Game"
    BOOK = "book", "Book"
    COMIC = "comic", "Comic"
    ALBUM = "album", "Album"
    PODCAST = "podcast", "Podcast"
    VIDEO = "video", "Video"
    COURSE = "course", "Course"


class Work(models.Model):
    """The abstract thing: a film, a series, a game."""

    kind = models.CharField(max_length=16, choices=Kind.choices)
    title = models.TextField()
    original_title = models.TextField(blank=True, default="")
    first_release_date = models.DateField(null=True, blank=True)
    facets = models.JSONField(default=list, blank=True)
    image = models.URLField(blank=True, default="")
    # Link back to the Yamtrack catalog row while Yamtrack is source of record.
    item = models.OneToOneField(
        "app.Item",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="work",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        ordering = ["title"]

    def __str__(self):
        """Return the title."""
        return self.title


class Edition(models.Model):
    """A season, volume, platform version or particular release."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="editions")
    number = models.PositiveIntegerField(null=True, blank=True)
    title = models.TextField(blank=True, default="")
    release_date = models.DateField(null=True, blank=True)
    item = models.OneToOneField(
        "app.Item",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="edition",
    )

    class Meta:
        """Model options."""

        ordering = ["work", "number"]

    def __str__(self):
        """Return a label."""
        return f"{self.work} / {self.title or self.number}"


class Part(models.Model):
    """An ordered piece of a work or edition: an episode, a chapter."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="parts")
    edition = models.ForeignKey(
        Edition,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="parts",
    )
    number = models.PositiveIntegerField(null=True, blank=True)
    title = models.TextField(blank=True, default="")
    item = models.OneToOneField(
        "app.Item",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="part",
    )

    class Meta:
        """Model options."""

        ordering = ["work", "edition", "number"]

    def __str__(self):
        """Return a label."""
        return f"{self.work} #{self.number}"


class ExternalId(models.Model):
    """An id in a provider's id space. The namespace includes the entity type."""

    work = models.ForeignKey(
        Work, on_delete=models.CASCADE, related_name="external_ids"
    )
    namespace = models.CharField(max_length=40)
    value = models.CharField(max_length=120)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["namespace", "value"],
                name="catalog_externalid_unique",
            ),
        ]

    def __str__(self):
        """Return namespace:value."""
        return f"{self.namespace}:{self.value}"


class FieldClaim(models.Model):
    """One provider's (or the user's) value for one field of a work."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="claims")
    field = models.CharField(max_length=60)
    value = models.JSONField()
    source = models.CharField(max_length=40)
    fetched_at = models.DateTimeField(auto_now=True)
    confidence = models.FloatField(default=1.0)
    user_locked = models.BooleanField(default=False)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["work", "field", "source"],
                name="catalog_fieldclaim_unique",
            ),
        ]
