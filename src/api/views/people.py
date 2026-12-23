"""Public profiles, and my own preferences and photo."""

from django.core.exceptions import ValidationError
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from app import public
from app.models import MediaTypes
from ownership.models import Entitlement
from social import privacy
from social.share_views import _entries
from users.accounts import MAX_UPLOAD, avatar_bytes
from users.forms import NotificationSettingsForm
from users.models import User

from .common import Library, doc, no_content, refuse
from .works import validated

PREFERENCES = [
    "language",
    "date_format",
    "time_format",
    "week_start_day",
    "rating_scale",
    "theme",
    "quick_watch_date",
    "clickable_media_cards",
    "progress_bar",
    "obfuscate_unseen_episodes",
    "hide_completed_recommendations",
    "hide_zero_rating",
    "show_adult_titles",
    "daily_digest_enabled",
    "release_notifications_enabled",
    *[f"{kind}_enabled" for kind in MediaTypes.values if kind != "episode"],
]


class MeSerializer(serializers.ModelSerializer):
    """My preferences. Notification addresses hold tokens, so are never returned."""

    class Meta:
        """Model options."""

        model = User
        fields = ["username", *PREFERENCES, "notification_urls"]
        read_only_fields = ["username"]
        extra_kwargs = {"notification_urls": {"write_only": True}}

    def validate_notification_urls(self, value):
        """Apply the check of the settings form."""
        form = NotificationSettingsForm()
        form.cleaned_data = {"notification_urls": value}
        try:
            return form.clean_notification_urls()
        except ValidationError as e:
            raise serializers.ValidationError(str(e)) from e


def _me(user):
    return {
        **MeSerializer(user).data,
        "has_avatar": bool(user.avatar or user.avatar_url),
    }


def _not_demo(user):
    if user.is_demo:
        refuse("Demo accounts are view-only.", 403)


# /api/v1/me/
class MeView(Library):
    """My account preferences."""

    @doc("me_get", "Get my preferences")
    def get(self, request):
        """Return them."""
        return Response(_me(request.user))

    @doc("me_patch", "Change my preferences", MeSerializer)
    def patch(self, request):
        """Change the given fields."""
        _not_demo(request.user)
        body = MeSerializer(request.user, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        body.save()
        return Response(_me(request.user))


class AvatarSerializer(serializers.Serializer):
    """A photo."""

    avatar = serializers.FileField()


# /api/v1/me/avatar/
class MyAvatarView(Library):
    """My profile photo."""

    parser_classes = [MultiPartParser]

    @doc("me_avatar_post", "Set my photo", AvatarSerializer)
    def post(self, request):
        """Store it cropped square."""
        _not_demo(request.user)
        upload = validated(AvatarSerializer, request)["avatar"]
        if upload.size > MAX_UPLOAD:
            refuse("Choose an image under 5 MB.")
        try:
            request.user.avatar = avatar_bytes(upload)
        except ValueError as e:
            refuse(str(e))
        request.user.avatar_url = ""
        request.user.save(update_fields=["avatar", "avatar_url"])
        return Response({"has_avatar": True})

    @doc("me_avatar_delete", "Remove my photo", status=204)
    def delete(self, request):
        """Remove it."""
        _not_demo(request.user)
        request.user.avatar, request.user.avatar_url = None, ""
        request.user.save(update_fields=["avatar", "avatar_url"])
        return no_content()


def _title(row):
    return {
        "title": row["work"].title,
        "kind": row["work"].kind,
        "status": row["status"],
        "rating": row["rating"],
        "review": row["review"],
        "spoiler": row["spoiler"],
    }


# /api/v1/users/[username]/[section]/
class PublicProfileView(Library):
    """What the public pages of one user show, under the same privacy rules."""

    @doc("user_profile_get", "Get a public profile")
    def get(self, request, username):
        """Recent activity and music."""
        return self.show(request, username)

    def show(self, request, username, section=""):
        """Recent activity and music, or the shared library or entries."""
        if section == "shared":
            owner = User.objects.filter(username=username, is_active=True).first()
            if owner and not privacy.publishes(owner, "shared", request.user):
                owner = None
            rows = _entries(owner, request.user) if owner else []
            if not rows and owner != request.user:
                refuse("No such profile.", 404)
            return Response({"results": [_title(row) for row in rows]})
        # 404 when private or when the owner switched the section off
        user = public._profile(request, username, section or "home")
        if section == "library":
            if not privacy.publishes(user, "holdings", request.user):
                refuse("No such profile.", 404)
            rows = (
                Entitlement.objects.filter(user=user, hidden=False)
                .exclude(work_id__in=privacy.hidden_works(user, request.user))
                .select_related("work")
                .order_by("work__title", "id")
            )
            return Response(
                {"results": [{"title": e.work.title, "store": e.store} for e in rows]}
            )
        return Response(
            {
                "username": user.username,
                "recent": [
                    {"title": m.item.title, "media_type": m.item.media_type}
                    for m in public._recent(user, request.user)
                ],
                "music": public._music(user, request.user),
            }
        )


# /api/v1/users/[username]/[library|shared]/
class PublicSectionView(PublicProfileView):
    """The public library or shared entries of one user."""

    @doc("user_section_get", "Get a public library or shared entries")
    def get(self, request, username, section):
        """Return one section."""
        return self.show(request, username, section)
