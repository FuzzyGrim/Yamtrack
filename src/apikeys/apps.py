"""App config for API keys."""

from django.apps import AppConfig


class ApiKeysConfig(AppConfig):
    """Register the apikeys app."""

    name = "apikeys"
    default_auto_field = "django.db.models.BigAutoField"
