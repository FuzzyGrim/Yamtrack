"""Who may see or change what. Every social query goes through here."""

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from ledger.models import Experience
from social.models import (
    Comment,
    FriendGroup,
    Friendship,
    Notification,
    PlanItem,
    PlanMember,
    PlanRsvp,
    PlanVote,
    SharedPlan,
)


class Denied(Exception):  # noqa: N818
    """The user may not do that."""


def notify(user, text, url=""):
    """Leave a notification for a user."""
    Notification.objects.create(user=user, text=text[:300], url=url[:300])


def friend_ids(user):
    """Return ids of users with an accepted friendship in either direction."""
    rows = Friendship.objects.filter(status="accepted").filter(
        Q(from_user=user) | Q(to_user=user)
    )
    ids = set()
    for row in rows:
        ids.update((row.from_user_id, row.to_user_id))
    ids.discard(user.id)
    return ids


def request_friend(user, username):
    """Ask another user to be friends; accept if they already asked."""
    other = get_user_model().objects.filter(username=username).first()
    if other is None or other == user:
        msg = "No such user"
        raise Denied(msg)
    back = Friendship.objects.filter(from_user=other, to_user=user).first()
    if back:
        if back.status != "accepted":
            back.status = "accepted"
            back.save()
            notify(other, f"{user.username} is now your friend", reverse("ml_social"))
        return back
    row, made = Friendship.objects.get_or_create(from_user=user, to_user=other)
    if made:
        notify(other, f"{user.username} wants to be friends", reverse("ml_social"))
    return row


def accept_friend(user, friendship_id):
    """Accept a request addressed to this user (and nobody else's)."""
    row = Friendship.objects.filter(pk=friendship_id, to_user=user).first()
    if row is None:
        msg = "No such request"
        raise Denied(msg)
    if row.status != "accepted":
        row.status = "accepted"
        row.save()
        url = reverse("ml_social")
        notify(row.from_user, f"{user.username} is now your friend", url)
    return row


def plans_for(user):
    """Plans the user owns or belongs to."""
    return SharedPlan.objects.filter(Q(owner=user) | Q(members__user=user)).distinct()


def get_plan(user, plan_id):
    """Return a plan the user may see, else raise Denied."""
    plan = plans_for(user).filter(pk=plan_id).first()
    if plan is None:
        msg = "No such plan"
        raise Denied(msg)
    return plan


def add_member(user, plan, username):
    """Owner adds a friend to the plan."""
    if plan.owner_id != user.id:
        msg = "Only the owner can add people"
        raise Denied(msg)
    other = get_user_model().objects.filter(username=username).first()
    if other is None or other.id not in friend_ids(user):
        msg = "Only friends can be added"
        raise Denied(msg)
    row, made = PlanMember.objects.get_or_create(plan=plan, user=other)
    if made:
        text = f"{user.username} added you to the plan {plan.title}"
        notify(other, text, reverse("ml_plan", args=[plan.id]))
    return row


def add_item(user, plan, work, note=""):
    """Add a work to the plan as a member."""
    get_plan(user, plan.id)
    return PlanItem.objects.get_or_create(
        plan=plan, work=work, defaults={"added_by": user, "note": note}
    )[0]


def ranked_items(plan):
    """Open works first, most voted first; ties go to priority, then the oldest."""
    return (
        plan.items.select_related("work", "added_by")
        .annotate(vote_count=Count("votes"))
        .order_by("done", "-vote_count", "-priority", "created_at", "id")
    )


def set_rsvp(user, plan_id, answer):
    """Say in, maybe or out for a plan the user may see."""
    plan = get_plan(user, plan_id)
    if answer not in PlanRsvp.Answer.values:
        msg = "Unknown answer"
        raise Denied(msg)
    PlanRsvp.objects.update_or_create(plan=plan, user=user, defaults={"answer": answer})


def toggle_vote(user, plan_id, item_id):
    """Vote for a work on a visible plan, or take the vote back."""
    item = get_plan(user, plan_id).items.filter(pk=item_id).first()
    if item is None:
        msg = "No such item"
        raise Denied(msg)
    vote, created = PlanVote.objects.get_or_create(item=item, user=user)
    if not created:
        vote.delete()


def log_together(user, plan_id, item_id):
    """Log one diary entry for everyone who answered "in" to a plan.

    Only somebody who is in may press it, and only those who are in get an entry:
    the answer is their consent. Pressing twice logs nothing new.
    """
    plan = get_plan(user, plan_id)
    item = plan.items.filter(pk=item_id).select_related("work").first()
    going = plan.rsvps.filter(answer=PlanRsvp.Answer.IN).filter(
        Q(user_id=plan.owner_id) | Q(user__in=plan.members.values("user"))
    )
    ids = set(going.values_list("user_id", flat=True))
    if item is None or user.id not in ids:
        msg = 'Answer "In" first'
        raise Denied(msg)
    now = timezone.now()
    for user_id in ids:
        Experience.objects.get_or_create(
            user_id=user_id,
            source="plan",
            source_ref=f"planitem:{item.pk}",
            defaults={"work": item.work, "started_at": now, "ended_at": now},
        )
    item.done = True
    item.save(update_fields=["done"])
    return len(ids)


def dated_items(user):
    """Open, dated works on every plan the user may see."""
    return PlanItem.objects.filter(
        plan__in=plans_for(user), done=False, planned_for__isnull=False
    ).select_related("plan", "work")


def visible_comments(user, work):
    """Own comments, plus others' that are for friends, your group or everyone."""
    friends = friend_ids(user)
    mine = FriendGroup.objects.filter(members=user)
    return Comment.objects.filter(work=work).filter(
        Q(author=user)
        | Q(visibility="friends", author_id__in=friends)
        | Q(visibility="group", group__in=mine, author_id__in=friends)
        | Q(visibility="public", author_id__in=friends)
        | Q(visibility="public", author__profile_private=False)
    )


def add_comment(
    user,
    work,
    body,
    *,
    parent=None,
    visibility="private",
    group_id=None,
    spoiler=False,
):
    """Post a comment. A reply must target a comment the user can see."""
    if visibility not in Comment.Visibility.values:
        msg = "Unknown audience"
        raise Denied(msg)
    group = None
    if visibility == "group":
        group = FriendGroup.objects.filter(owner=user, pk=group_id or 0).first()
        if group is None:
            msg = "No such group"
            raise Denied(msg)
    if (
        parent is not None
        and not visible_comments(user, work).filter(pk=parent.pk).exists()
    ):
        msg = "Cannot reply there"
        raise Denied(msg)
    comment = Comment.objects.create(
        author=user,
        work=work,
        body=body,
        parent=parent,
        visibility=visibility,
        group=group,
        spoiler=spoiler,
    )
    # only tell somebody who can actually read the reply
    if (
        parent is not None
        and parent.author_id != user.id
        and visible_comments(parent.author, work).filter(pk=comment.pk).exists()
    ):
        text = f"{user.username} replied to your comment on {work.title}"
        notify(parent.author, text, reverse("ml_comments", args=[work.pk]))
    return comment
