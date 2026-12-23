"""Friends, shared plans and comments."""

from http import HTTPStatus as HTTP  # noqa: N814

from django.db.models import Q
from rest_framework import serializers
from rest_framework.response import Response

from social import access
from social.models import Comment, Friendship, SharedPlan

from .common import Library, doc, found, page, refuse
from .works import get_work, validated


class UsernameSerializer(serializers.Serializer):
    """Who."""

    username = serializers.CharField(max_length=150)


class PlanInputSerializer(serializers.Serializer):
    """A new shared plan."""

    title = serializers.CharField(max_length=120)


class PlanItemInputSerializer(serializers.Serializer):
    """A work to plan."""

    work_id = serializers.IntegerField()
    note = serializers.CharField(max_length=200, required=False, default="")
    planned_for = serializers.DateField(required=False)


class PlanAnswerSerializer(serializers.Serializer):
    """Whether I am in."""

    answer = serializers.CharField(max_length=5)


def _call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except access.Denied as e:
        message = str(e)
        refuse(message, HTTP.NOT_FOUND if "No such" in message else HTTP.BAD_REQUEST)


def _friendship(row):
    return {
        "id": row.pk,
        "from": row.from_user.username,
        "to": row.to_user.username,
        "status": row.status,
    }


def _plan(plan):
    return {"id": plan.pk, "title": plan.title, "owner": plan.owner.username}


# /api/v1/friends/
class FriendsView(Library):
    """Friendships in both directions."""

    @doc("friends_get", "Get friends and requests")
    def get(self, request):
        """List accepted and pending friendships."""
        rows = (
            Friendship.objects.filter(
                Q(from_user=request.user) | Q(to_user=request.user)
            )
            .select_related("from_user", "to_user")
            .order_by("id")
        )
        return page(request, rows, _friendship)

    @doc("friends_post", "Ask to be friends", UsernameSerializer, status=201)
    def post(self, request):
        """Send a request, or accept one already received."""
        name = validated(UsernameSerializer, request)["username"]
        row = _call(access.request_friend, request.user, name)
        return Response(_friendship(row), status=HTTP.CREATED)


# /api/v1/friends/[friendship_id]/accept/
class FriendAcceptView(Library):
    """Accept a request sent to me."""

    @doc("friend_accept_post", "Accept a friend request")
    def post(self, request, friendship_id):
        """Accept it."""
        row = _call(access.accept_friend, request.user, friendship_id)
        return Response(_friendship(row))


# /api/v1/plans/
class PlansView(Library):
    """Plans I own or belong to."""

    @doc("plans_get", "Get shared plans")
    def get(self, request):
        """List my plans."""
        rows = access.plans_for(request.user).select_related("owner").order_by("id")
        return page(request, rows, _plan)

    @doc("plans_post", "Create a shared plan", PlanInputSerializer, status=201)
    def post(self, request):
        """Create a plan I own."""
        title = validated(PlanInputSerializer, request)["title"]
        plan = SharedPlan.objects.create(owner=request.user, title=title)
        return Response(_plan(plan), status=HTTP.CREATED)


# /api/v1/plans/[plan_id]/
class PlanDetailView(Library):
    """One plan with members, answers and works."""

    @doc("plan_detail_get", "Get a shared plan")
    def get(self, request, plan_id):
        """Return the plan."""
        plan = _call(access.get_plan, request.user, plan_id)
        return Response(
            {
                **_plan(plan),
                "members": [
                    m.user.username for m in plan.members.select_related("user")
                ],
                "answers": {
                    r.user.username: r.answer for r in plan.rsvps.select_related("user")
                },
                "items": [
                    {
                        "id": i.pk,
                        "work_id": i.work_id,
                        "title": i.work.title,
                        "note": i.note,
                        "done": i.done,
                        "votes": i.vote_count,
                        "planned_for": i.planned_for,
                    }
                    for i in access.ranked_items(plan)
                ],
            }
        )


# /api/v1/plans/[plan_id]/members/
class PlanMembersView(Library):
    """Add a friend to my plan."""

    @doc("plan_members_post", "Add a member", UsernameSerializer, status=201)
    def post(self, request, plan_id):
        """Only the owner can, and only friends."""
        plan = _call(access.get_plan, request.user, plan_id)
        name = validated(UsernameSerializer, request)["username"]
        _call(access.add_member, request.user, plan, name)
        return Response({"username": name}, status=HTTP.CREATED)


# /api/v1/plans/[plan_id]/items/
class PlanItemsView(Library):
    """Add a work to a plan."""

    @doc("plan_items_post", "Add a work", PlanItemInputSerializer, status=201)
    def post(self, request, plan_id):
        """Add it once."""
        plan = _call(access.get_plan, request.user, plan_id)
        data = validated(PlanItemInputSerializer, request)
        item = _call(
            access.add_item,
            request.user,
            plan,
            get_work(data["work_id"]),
            data["note"],
        )
        if data.get("planned_for"):
            item.planned_for = data["planned_for"]
            item.save(update_fields=["planned_for"])
        return Response({"id": item.pk}, status=HTTP.CREATED)


# /api/v1/plans/[plan_id]/items/[item_id]/[vote|done|together]/
class PlanItemActionView(Library):
    """Vote for, tick off or log a planned work."""

    @doc("plan_item_action_post", "Vote, tick off or log together")
    def post(self, request, plan_id, item_id, action):
        """Vote toggles; together logs for everyone who is in."""
        plan = _call(access.get_plan, request.user, plan_id)
        item = found(plan.items.all(), pk=item_id)
        logged = 0
        if action == "vote":
            _call(access.toggle_vote, request.user, plan_id, item_id)
        elif action == "together":
            logged = _call(access.log_together, request.user, plan_id, item_id)
        else:
            item.done = True
            item.save(update_fields=["done"])
        return Response({"id": item.pk, "logged": logged})


# /api/v1/plans/[plan_id]/rsvp/
class PlanRsvpView(Library):
    """Say whether I am in."""

    @doc("plan_rsvp_put", "Answer a plan", PlanAnswerSerializer)
    def put(self, request, plan_id):
        """Set in, maybe or out."""
        answer = validated(PlanAnswerSerializer, request)["answer"]
        _call(access.set_rsvp, request.user, plan_id, answer)
        return Response({"answer": answer})


class CommentInputSerializer(serializers.Serializer):
    """A comment on a work."""

    body = serializers.CharField(max_length=10000)
    parent_id = serializers.IntegerField(required=False)
    visibility = serializers.ChoiceField(
        choices=["private", "friends"], required=False, default="private"
    )
    spoiler = serializers.BooleanField(required=False, default=False)


def _comment(row):
    return {
        "id": row.pk,
        "author": row.author.username,
        "parent_id": row.parent_id,
        "body": row.body,
        "spoiler": row.spoiler,
        "visibility": row.visibility,
        "created_at": row.created_at,
    }


# /api/v1/works/[work_id]/comments/
class CommentsView(Library):
    """Comments I may see on a work."""

    @doc("work_comments_get", "Get comments")
    def get(self, request, work_id):
        """Mine and my friends' shared ones."""
        rows = access.visible_comments(request.user, get_work(work_id))
        return page(request, rows.select_related("author").order_by("id"), _comment)

    @doc("work_comments_post", "Comment", CommentInputSerializer, status=201)
    def post(self, request, work_id):
        """Post a comment or a reply."""
        work = get_work(work_id)
        data = validated(CommentInputSerializer, request)
        parent = None
        if "parent_id" in data:
            parent = found(Comment.objects.filter(work=work), pk=data["parent_id"])
        row = _call(
            access.add_comment,
            request.user,
            work,
            data["body"],
            parent=parent,
            visibility=data["visibility"],
            spoiler=data["spoiler"],
        )
        return Response(_comment(row), status=HTTP.CREATED)
