"""Which account the server-wide services (Last.fm and so on) belong to."""

from django.conf import settings
from django.contrib.auth import get_user_model


def sync_user():
    """Return ML_SYNC_USER's account, else the first one, else None."""
    users = get_user_model().objects.order_by("id")
    if settings.ML_SYNC_USER:
        return users.filter(username=settings.ML_SYNC_USER).first()
    return users.first()
