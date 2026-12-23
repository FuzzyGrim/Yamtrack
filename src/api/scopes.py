"""API key scopes for the REST API: every view declares what it needs."""

from rest_framework import views as drf_views


class LibraryView(drf_views.APIView):
    """Base of the views over the media library."""

    read_scope = "library:read"
    write_scope = "library:write"


class ListensView(drf_views.APIView):
    """Base of the read-only views over the listening history."""

    read_scope = "listens:read"
