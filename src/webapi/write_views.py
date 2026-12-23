"""Edit artists, albums and songs (scope library:write)."""

import functools
import uuid

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from apikeys.scopes import requires_scope
from listens import editing, entities
from listens.models import Artist
from webapi.helpers import error
from webapi.params import BadParamError, bad_params, body_data, id_field, text_field
from webapi.serializers import KINDS, image_uuid

MAX_URL = 2000
MAX_ARTISTS = 50
VARIOUS_NAME = "Various Artists"


def _write(method):
    """Decorate a write: scope, method, bad input as 400, the caller's row or 404."""

    def decorator(view):
        @functools.wraps(view)
        def wrapped(request, kind, pk, **kwargs):
            model = KINDS[kind][0]
            row = model.objects.filter(user=request.api_caller.user, pk=pk).first()
            if row is None:
                return error(404, f"{kind[:-1]} with specified id could not be found")
            try:
                return view(request, kind, row, **kwargs) or HttpResponse(status=204)
            except editing.EditError as exc:
                return error(400, str(exc))

        for wrap in (
            bad_params,
            require_http_methods([method]),
            requires_scope("library:write"),
            login_not_required,
        ):
            wrapped = wrap(wrapped)
        return wrapped

    return decorator


def _own_artist(request, pk):
    """Return one of the caller's artists, else 400."""
    artist = Artist.objects.filter(user=request.api_caller.user, pk=pk).first()
    if artist is None:
        msg = "artist not found"
        raise BadParamError(msg)
    return artist


@_write("DELETE")
def delete(request, kind, row):  # noqa: ARG001
    """Delete the thing and the listens that go with it."""
    editing.delete(row)


@_write("POST")
def merge(request, kind, row):
    """Fold merge_from_id into this one."""
    data = body_data(request)
    source = KINDS[kind][0].objects.filter(
        user=request.api_caller.user, pk=id_field(data, "merge_from_id")
    )
    source = source.first()
    if source is None:
        return error(404, f"{kind[:-1]} to merge from could not be found")
    replace = data.get("replace_image") in (True, "true")
    if kind == "albums":
        if source.cover_url and (replace or not row.cover_url):
            row.cover_url = source.cover_url
            row.save(update_fields=["cover_url"])
    elif kind == "artists" and source.image_url and (replace or not row.image_url):
        row.image_url = source.image_url
        row.save(update_fields=["image_url"])
    editing.merge(source, row)
    return None


@_write("POST")
def add_alias(request, kind, row):  # noqa: ARG001
    """Add a name."""
    editing.add_alias(row, text_field(body_data(request), "alias"))
    return HttpResponse(status=201)


@_write("DELETE")
def delete_alias(request, kind, row):  # noqa: ARG001
    """Remove a name."""
    editing.delete_alias(row, text_field(body_data(request), "alias"))


@_write("PATCH")
def primary_alias(request, kind, row):  # noqa: ARG001
    """Choose which name is shown."""
    editing.set_primary(row, text_field(body_data(request), "alias"))


@_write("PATCH")
def update(request, kind, row):
    """Set the MusicBrainz id, or whether an album is by various artists."""
    data = body_data(request)
    mbid = data.get("mbid")
    various = data.get("is_various_artists") if kind == "albums" else None
    if mbid is None and various is None:
        msg = "no changes specified"
        raise BadParamError(msg)
    if mbid is not None:
        try:
            row.mbid = str(uuid.UUID(str(mbid)))
        except ValueError as exc:
            msg = "invalid mbid"
            raise BadParamError(msg) from exc
        row.save(update_fields=["mbid"])
    if various is not None:
        artist = entities.artist_for(row.user, VARIOUS_NAME)
        if various in (True, "true"):
            row.artists.add(artist)
        else:
            row.artists.remove(artist)


@_write("PATCH")
def image(request, kind, row):
    """Point the image at image_url. Nothing is downloaded and uploads are refused."""
    url = text_field(body_data(request), "image_url", MAX_URL)
    try:
        URLValidator(schemes=["http", "https"])(url)
    except ValidationError as exc:
        msg = "image_url must be an http or https address"
        raise BadParamError(msg) from exc
    field = "image_url" if kind == "artists" else "cover_url"
    setattr(row, field, url)
    row.save(update_fields=[field])
    return JsonResponse({"success": True, "image": image_uuid(kind, row.pk)})


@_write("PATCH")
def primary(request, kind, row, artist_id):  # noqa: ARG001
    """Mark or unmark an artist of an album or song as the primary one."""
    flag = body_data(request).get("is_primary")
    if flag not in (True, False, "true", "false"):
        msg = "is_primary is required"
        raise BadParamError(msg)
    artist = _own_artist(request, artist_id)
    if not row.artists.filter(pk=artist.pk).exists():
        return error(404, "artist is not credited here")
    if flag in (True, "true"):
        row.primary_artist = artist
    elif row.primary_artist_id == artist.pk:
        row.primary_artist = None
    row.save(update_fields=["primary_artist"])
    return None


@_write("POST")
def add_artists(request, kind, row):  # noqa: ARG001
    """Credit more artists on a song."""
    ids = body_data(request).get("artist_ids")
    if not isinstance(ids, list) or not 0 < len(ids) <= MAX_ARTISTS:
        msg = "artist_ids is required"
        raise BadParamError(msg)
    found = [
        _own_artist(request, id_field({"artist_ids": i}, "artist_ids")) for i in ids
    ]
    row.artists.add(*found)


@_write("DELETE")
def remove_artist(request, kind, row, artist_id):  # noqa: ARG001
    """Drop an artist from a song; the last one stays."""
    artist = _own_artist(request, artist_id)
    if list(row.artists.values_list("pk", flat=True)) == [artist.pk]:
        msg = "a track needs at least one artist"
        raise BadParamError(msg)
    row.artists.remove(artist)
    if row.primary_artist_id == artist.pk:
        row.primary_artist = None
        row.save(update_fields=["primary_artist"])
