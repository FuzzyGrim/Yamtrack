"""Friends, shared plans and threaded comments. Access is decided in access.py."""

# ruff: noqa: DJ008
from django.conf import settings
from django.db import models
from django.db.models import Q

USER = settings.AUTH_USER_MODEL


class GuestRating(models.Model):
    """A score from somebody without an account, sent through the owner's link."""

    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    item = models.ForeignKey("app.Item", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=40)
    score = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        ordering = ["-created_at"]


class GiftClaim(models.Model):
    """Somebody said they will give the owner this title. The owner never sees it."""

    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    item = models.ForeignKey("app.Item", on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["owner", "item"], name="social_giftclaim_once"
            )
        ]


class Friendship(models.Model):
    """A request from one user to another; accepted makes them friends."""

    class Status(models.TextChoices):
        """Request state."""

        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"

    from_user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    to_user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["from_user", "to_user"], name="social_friendship_unique"
            ),
            models.CheckConstraint(
                condition=~Q(from_user=models.F("to_user")),
                name="social_friendship_not_self",
            ),
        ]


class SharedPlan(models.Model):
    """A plan (what to watch or play) several users can add to."""

    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=120)
    personal = models.BooleanField(default=False)  # the owner's own wants
    created_at = models.DateTimeField(auto_now_add=True)


class PlanMember(models.Model):
    """A user allowed to see and add to a shared plan."""

    plan = models.ForeignKey(
        SharedPlan, on_delete=models.CASCADE, related_name="members"
    )
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["plan", "user"], name="social_planmember_unique"
            )
        ]


class PlanItem(models.Model):
    """One work on a shared plan."""

    plan = models.ForeignKey(SharedPlan, on_delete=models.CASCADE, related_name="items")
    work = models.ForeignKey("catalog.Work", on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    note = models.CharField(max_length=200, blank=True, default="")
    done = models.BooleanField(default=False)
    priority = models.PositiveSmallIntegerField(default=0)  # 0 none, 1 low to 3 high
    planned_for = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["plan", "work"], name="social_planitem_unique"
            )
        ]


class PlanRsvp(models.Model):
    """One person's in, maybe or out for a plan."""

    class Answer(models.TextChoices):
        """Attendance answer."""

        IN = "in", "In"
        MAYBE = "maybe", "Maybe"
        OUT = "out", "Out"

    plan = models.ForeignKey(SharedPlan, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    answer = models.CharField(max_length=5, choices=Answer.choices)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["plan", "user"], name="social_planrsvp_unique"
            )
        ]


class PlanVote(models.Model):
    """One person's vote for a work on a plan."""

    item = models.ForeignKey(PlanItem, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["item", "user"], name="social_planvote_unique"
            )
        ]


class Audience(models.TextChoices):
    """Who may see a shared entry or list. No row at all means private."""

    PRIVATE = "private", "Only me"
    FRIENDS = "friends", "Friends"
    GROUP = "group", "A friend group"
    PUBLIC = "public", "Public"
    LINK = "link", "Anyone with the link"


class FriendGroup(models.Model):
    """A named set of friends of one owner."""

    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=60)
    members = models.ManyToManyField(USER, blank=True, related_name="+")

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["owner", "name"], name="social_friendgroup_unique"
            )
        ]

    def __str__(self):
        """Return the name."""
        return self.name


class EntryShare(models.Model):
    """Who may see one user's entry on a work, or one field of it."""

    class Field(models.TextChoices):
        """The whole entry, or a field that can be narrower than the entry."""

        ENTRY = "entry", "Entry"
        RATING = "rating", "Rating"
        REVIEW = "review", "Words"
        HOLDING = "holding", "Copies I hold"
        PLAN = "plan", "Want"

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    work = models.ForeignKey("catalog.Work", on_delete=models.CASCADE, related_name="+")
    field = models.CharField(max_length=8, choices=Field.choices, default=Field.ENTRY)
    audience = models.CharField(max_length=8, choices=Audience.choices)
    group = models.ForeignKey(
        FriendGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "work", "field"], name="social_entryshare_unique"
            )
        ]


class ListShare(models.Model):
    """Who may read a custom list besides its owner and collaborators."""

    custom_list = models.OneToOneField(
        "lists.CustomList", on_delete=models.CASCADE, related_name="share"
    )
    audience = models.CharField(max_length=8, choices=Audience.choices)
    group = models.ForeignKey(
        FriendGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class Comment(models.Model):
    """A threaded comment on a work: private, or for friends, a group or everyone."""

    class Visibility(models.TextChoices):
        """Who can read it."""

        PRIVATE = "private", "Only me"
        FRIENDS = "friends", "Friends"
        GROUP = "group", "A friend group"
        PUBLIC = "public", "Public"

    author = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    work = models.ForeignKey("catalog.Work", on_delete=models.CASCADE, related_name="+")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies"
    )
    body = models.TextField()
    spoiler = models.BooleanField(default=False)
    visibility = models.CharField(
        max_length=8, choices=Visibility.choices, default=Visibility.PRIVATE
    )
    group = models.ForeignKey(
        FriendGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        ordering = ["created_at", "id"]


class Reaction(models.Model):
    """One person's reaction to another's shared entry."""

    class Kind(models.TextChoices):
        """What the reaction says."""

        LIKE = "like", "Like"
        LOVE = "love", "Love"
        LAUGH = "laugh", "Laugh"

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    work = models.ForeignKey("catalog.Work", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=5, choices=Kind.choices)

    class Meta:
        """Model options."""

        constraints = [
            models.UniqueConstraint(
                fields=["user", "owner", "work"], name="social_reaction_unique"
            )
        ]


class Notification(models.Model):
    """Something another person did that concerns this user."""

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=300)
    url = models.CharField(max_length=300, blank=True, default="")
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        ordering = ["-created_at", "-id"]
