"""Friends, shared plans and threaded comments. Access is decided in access.py."""

# ruff: noqa: DJ008
from django.conf import settings
from django.db import models
from django.db.models import Q

USER = settings.AUTH_USER_MODEL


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


class Comment(models.Model):
    """A threaded comment on a work, private or visible to friends."""

    class Visibility(models.TextChoices):
        """Who can read it."""

        PRIVATE = "private", "Only me"
        FRIENDS = "friends", "Friends"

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
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Model options."""

        ordering = ["created_at", "id"]
