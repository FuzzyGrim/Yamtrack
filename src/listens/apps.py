from django.apps import AppConfig


class ListensConfig(AppConfig):
    """listens app configuration."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "listens"

    def ready(self):
        """Watch for loved songs."""
        from listens import signals  # noqa: PLC0415

        signals.connect()
