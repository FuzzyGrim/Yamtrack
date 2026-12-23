"""The caller's account (GET, PATCH /user) and purging their music data."""

from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_http_methods

from apikeys.scopes import requires_scope
from listens import editing
from webapi.helpers import error
from webapi.params import BadParamError, bad_params, body_data, text_field


@login_not_required
@requires_scope("profile:read")
@require_GET
def me(request):
    """Return Koito's user."""
    user = request.api_caller.user
    role = "admin" if user.is_superuser else "user"
    return JsonResponse({"id": user.pk, "username": user.username, "role": role})


# keys:manage, not library:write: a key that could set the password would own
# the account.
@login_not_required
@requires_scope("keys:manage")
@require_http_methods(["PATCH"])
@bad_params
def update(request):
    """Change the username, the password or both."""
    data = body_data(request)
    user = request.api_caller.user
    if user.is_demo:
        return error(403, "the demo account cannot be changed")
    password = data.get("password")
    if data.get("username") is None and password is None:
        msg = "no changes specified"
        raise BadParamError(msg)
    try:
        if data.get("username") is not None:
            user.username = text_field(data, "username", 150)
            user.clean_fields(
                exclude=[f.name for f in user._meta.fields if f.name != "username"]
            )
            user.validate_unique()
        if password is not None:
            if not isinstance(password, str):
                msg = "password must be text"
                raise BadParamError(msg)
            validate_password(password, user)
            user.set_password(password)
    except ValidationError as exc:
        return error(400, " ".join(exc.messages))
    user.save()
    # Keep the session that changed its own password signed in.
    if password is not None and request.user.pk == user.pk:
        update_session_auth_hash(request, user)
    return HttpResponse(status=204)


@login_not_required
@requires_scope("keys:manage")
@require_http_methods(["DELETE"])
def purge(request):
    """Delete all of the caller's listens, songs, albums and artists."""
    editing.purge(request.api_caller.user)
    return HttpResponse(status=204)
