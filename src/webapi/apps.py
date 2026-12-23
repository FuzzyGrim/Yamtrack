from django.apps import AppConfig


class WebapiConfig(AppConfig):
    """Web API app: read endpoints for listens, top lists, stats and search."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "webapi"
