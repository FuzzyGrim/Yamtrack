"""The listen ledger: one row per time you heard a track, many sources per row."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Listen(models.Model):
    """One listen. Several sources can confirm it through ListenSource rows."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    listened_at = models.DateTimeField(db_index=True)
    artist = models.TextField()
    track = models.TextField()
    release = models.TextField(blank=True, default="")
    recording_mbid = models.CharField(max_length=36, blank=True, default="")
    name_key = models.CharField(max_length=300, db_index=True)
    track_ms = models.PositiveIntegerField(null=True, blank=True)
    played_ms = models.PositiveIntegerField(null=True, blank=True)
    client = models.CharField(max_length=80, blank=True, default="")
    raw = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    song = models.ForeignKey(
        "listens.Track",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="listens",
    )

    class Meta:
        """Newest first; the common query is by user and time."""

        ordering = ["-listened_at"]
        indexes = [models.Index(fields=["user", "listened_at"])]

    def __str__(self):
        """Return artist and track."""
        return f"{self.artist} - {self.track}"


class Outbound(models.Model):
    """One listen waiting to be sent on to an outside service, or already sent."""

    listen = models.ForeignKey(Listen, on_delete=models.CASCADE, related_name="+")
    service = models.CharField(max_length=20)
    tries = models.PositiveSmallIntegerField(default=0)
    next_try = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        """A listen goes to each service once."""

        constraints = [
            models.UniqueConstraint(
                fields=["listen", "service"], name="listens_outbound_once"
            )
        ]
        indexes = [models.Index(fields=["service", "sent_at", "next_try"])]

    def __str__(self):
        """Name the service and the listen."""
        return f"{self.service}: {self.listen_id}"


class ListenSource(models.Model):
    """Where a listen was seen. (source, source_ref) is unique."""

    listen = models.ForeignKey(Listen, on_delete=models.CASCADE, related_name="sources")
    source = models.CharField(max_length=80)
    source_ref = models.CharField(max_length=200)

    class Meta:
        """One row per (source, ref), so an import can be repeated safely."""

        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_ref"], name="listens_source_unique"
            )
        ]

    def __str__(self):
        """Return the source and its reference."""
        return f"{self.source}:{self.source_ref}"


class Artist(models.Model):
    """One artist you have heard. Multi-artist strings are split into several."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.TextField()
    key = models.CharField(max_length=300)
    mbid = models.CharField(max_length=36, blank=True, default="")
    aliases = models.JSONField(default=list, blank=True)
    # Other keys later scrobbles match this row by (aliases and merged rows).
    extra_keys = models.JSONField(default=list, blank=True)
    image_url = models.TextField(blank=True, default="")

    class Meta:
        """One row per folded name and user."""

        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="artist_key_unique")
        ]

    def __str__(self):
        """Return the name."""
        return self.name


class Release(models.Model):
    """An album, single or EP, identified by its title and first artist."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.TextField()
    key = models.CharField(max_length=300)
    artists = models.ManyToManyField(Artist, related_name="releases", blank=True)
    mbid = models.CharField(max_length=36, blank=True, default="")
    nav_id = models.CharField(max_length=64, blank=True, default="")
    cover_url = models.TextField(blank=True, default="")
    cover_tried = models.BooleanField(default=False)
    aliases = models.JSONField(default=list, blank=True)
    extra_keys = models.JSONField(default=list, blank=True)
    primary_artist = models.ForeignKey(
        Artist, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    work = models.ForeignKey(
        "catalog.Work", null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        """One row per folded title, first artist and user."""

        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="release_key_unique")
        ]

    def __str__(self):
        """Return the title."""
        return self.title


class Track(models.Model):
    """One song. key equals Listen.name_key, so every source lands on one row."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.TextField()
    key = models.CharField(max_length=300)
    artist_text = models.TextField()
    artists = models.ManyToManyField(Artist, related_name="tracks", blank=True)
    release = models.ForeignKey(
        Release,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tracks",
    )
    mbid = models.CharField(max_length=36, blank=True, default="")
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    aliases = models.JSONField(default=list, blank=True)
    extra_keys = models.JSONField(default=list, blank=True)
    primary_artist = models.ForeignKey(
        Artist, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        """One row per name key and user."""

        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="track_key_unique")
        ]

    def __str__(self):
        """Return artist and title."""
        return f"{self.artist_text} - {self.title}"


class NowPlaying(models.Model):
    """What a player reported playing right now (ListenBrainz playing_now)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source = models.CharField(max_length=80, blank=True, default="")
    artist = models.TextField()
    track = models.TextField()
    release = models.TextField(blank=True, default="")
    track_ms = models.PositiveIntegerField(null=True, blank=True)
    client = models.CharField(max_length=80, blank=True, default="")
    started_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """One row per user and player, so a PC and a phone can both show."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "source"], name="nowplaying_source_unique"
            )
        ]

    def __str__(self):
        """Return artist and track."""
        return f"{self.artist} - {self.track}"


class Take(models.Model):
    """Your commentary on one artist, album or song: rating, words, love, tags."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    artist = models.ForeignKey(
        Artist, null=True, blank=True, on_delete=models.CASCADE, related_name="takes"
    )
    release = models.ForeignKey(
        Release, null=True, blank=True, on_delete=models.CASCADE, related_name="takes"
    )
    track = models.ForeignKey(
        Track, null=True, blank=True, on_delete=models.CASCADE, related_name="takes"
    )
    rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    text = models.TextField(blank=True, default="")
    loved = models.BooleanField(default=False)
    tags = models.JSONField(default=list, blank=True)
    visibility = models.CharField(max_length=10, default="private")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """One take per subject and user, and exactly one subject."""

        ordering = ["-updated_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        artist__isnull=False, release__isnull=True, track__isnull=True
                    )
                    | models.Q(
                        artist__isnull=True, release__isnull=False, track__isnull=True
                    )
                    | models.Q(
                        artist__isnull=True, release__isnull=True, track__isnull=False
                    )
                ),
                name="take_one_subject",
            ),
            models.UniqueConstraint(
                fields=["user", "artist"],
                condition=models.Q(artist__isnull=False),
                name="take_artist_unique",
            ),
            models.UniqueConstraint(
                fields=["user", "release"],
                condition=models.Q(release__isnull=False),
                name="take_release_unique",
            ),
            models.UniqueConstraint(
                fields=["user", "track"],
                condition=models.Q(track__isnull=False),
                name="take_track_unique",
            ),
        ]

    def __str__(self):
        """Return the kind and subject."""
        return f"{self.kind}: {self.subject}"

    @property
    def stars(self):
        """Return the rating as stars with one decimal, or an empty string."""
        return f"{float(self.rating) / 2:.1f}" if self.rating is not None else ""

    @property
    def subject(self):
        """Return the artist, release or track this take is about."""
        return self.artist or self.release or self.track

    @property
    def kind(self):
        """Return artist, album or song."""
        if self.artist_id:
            return "artist"
        return "album" if self.release_id else "song"


class Note(models.Model):
    """A reaction and short note on one moment of listening to a song."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    track = models.ForeignKey(Track, on_delete=models.CASCADE, related_name="notes")
    listen = models.ForeignKey(
        Listen, null=True, blank=True, on_delete=models.SET_NULL, related_name="notes"
    )
    reaction = models.CharField(max_length=12, blank=True, default="")
    text = models.TextField(blank=True, default="")
    visibility = models.CharField(max_length=10, default="private")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Newest first."""

        ordering = ["-created_at"]

    def __str__(self):
        """Return the song and reaction."""
        return f"{self.track_id} {self.reaction}"
