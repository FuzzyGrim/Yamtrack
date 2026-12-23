"""Shared catalog: Work, Edition, Part, ExternalId and field provenance."""

# ruff: noqa: DJ008
from django.conf import settings
from django.db import models

from catalog import taxonomy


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
    OTHER = "other", "Other"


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

    @property
    def cover(self):
        """The picture to show: its own image, else the tracker row's."""
        if self.image:
            return self.image
        picture = getattr(self.item, "image", "") if self.item_id else ""
        return "" if not picture or "none" in picture else picture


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


class Credit(models.Model):
    """Who made a work: director, studio, author, artist."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="credits")
    name = models.CharField(max_length=200)
    key = models.CharField(max_length=200, db_index=True)
    role = models.CharField(max_length=20)

    class Meta:
        """One row per work, person and role."""

        ordering = ["role", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["work", "key", "role"], name="catalog_credit_unique"
            ),
        ]

    def __str__(self):
        """Return name and role."""
        return f"{self.name} ({self.role})"


class CreatorFollow(models.Model):
    """A creator whose new releases a user wants to hear about."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=200)
    key = models.CharField(max_length=200)

    class Meta:
        """One follow per person."""

        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "key"], name="catalog_follow_unique"
            )
        ]

    def __str__(self):
        """Return the name."""
        return self.name


class BookDetail(models.Model):
    """Typed facts about a book work."""

    work = models.OneToOneField(Work, on_delete=models.CASCADE, related_name="book")
    authors = models.TextField(blank=True, default="")
    isbn = models.CharField(max_length=20, blank=True, default="")
    publisher = models.CharField(max_length=200, blank=True, default="")
    pages = models.PositiveIntegerField(null=True, blank=True)
    narrator = models.CharField(max_length=200, blank=True, default="")
    audiobook = models.BooleanField(default=False)
    category = models.CharField(
        max_length=32,
        blank=True,
        default="",
        choices=[(name, name) for name in taxonomy.names()],
    )


class ComicDetail(models.Model):
    """Typed facets of a comic work: where it comes from and how it is read."""

    class Origin(models.TextChoices):
        """Country or tradition."""

        MANGA = "manga", "Manga"
        MANHWA = "manhwa", "Manhwa"
        MANHUA = "manhua", "Manhua"
        WESTERN = "western", "Western comic"
        BD = "bd", "Bande dessinee"
        OTHER = "other", "Other"

    class Format(models.TextChoices):
        """Publication format."""

        SERIES = "series", "Series"
        ONE_SHOT = "one_shot", "One-shot"
        WEBTOON = "webtoon", "Webtoon"
        GRAPHIC_NOVEL = "graphic_novel", "Graphic novel"
        ANTHOLOGY = "anthology", "Anthology"
        FOUR_KOMA = "four_koma", "4-koma"

    class Demographic(models.TextChoices):
        """Target audience."""

        SHONEN = "shonen", "Shonen"
        SEINEN = "seinen", "Seinen"
        SHOUJO = "shoujo", "Shoujo"
        JOSEI = "josei", "Josei"
        KODOMO = "kodomo", "Kodomo"
        NONE = "", "None"

    class Publication(models.TextChoices):
        """Where the publication stands."""

        ONGOING = "ongoing", "Ongoing"
        COMPLETED = "completed", "Completed"
        HIATUS = "hiatus", "On hiatus"
        CANCELLED = "cancelled", "Cancelled"

    class Direction(models.TextChoices):
        """Reading direction."""

        LTR = "ltr", "Left to right"
        RTL = "rtl", "Right to left"
        VERTICAL = "vertical", "Vertical scroll"

    work = models.OneToOneField(Work, on_delete=models.CASCADE, related_name="comic")
    origin = models.CharField(max_length=10, choices=Origin, blank=True, default="")
    format = models.CharField(max_length=15, choices=Format, blank=True, default="")
    demographic = models.CharField(
        max_length=10, choices=Demographic, blank=True, default=""
    )
    publication_status = models.CharField(
        max_length=10, choices=Publication, blank=True, default=""
    )
    reading_direction = models.CharField(
        max_length=10, choices=Direction, blank=True, default=""
    )
    colour = models.BooleanField(null=True, blank=True)
    authors = models.TextField(blank=True, default="")


class BoardGameDetail(models.Model):
    """Typed facts about a board game work."""

    work = models.OneToOneField(
        Work, on_delete=models.CASCADE, related_name="boardgame"
    )
    min_players = models.PositiveSmallIntegerField(null=True, blank=True)
    max_players = models.PositiveSmallIntegerField(null=True, blank=True)
    minutes = models.PositiveIntegerField(null=True, blank=True)
    min_age = models.PositiveSmallIntegerField(null=True, blank=True)
    designers = models.CharField(max_length=500, blank=True, default="")


class VisualNovelDetail(models.Model):
    """Typed facts about a visual novel work."""

    work = models.OneToOneField(
        Work, on_delete=models.CASCADE, related_name="visual_novel"
    )
    vndb_id = models.CharField(max_length=12, blank=True, default="")
    minutes = models.PositiveIntegerField(null=True, blank=True)
    developers = models.CharField(max_length=500, blank=True, default="")
