from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    """Integrations app config."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations"

    def ready(self):
        """Queue pushes to other services when watches are saved."""
        from integrations import signals  # noqa: PLC0415

        signals.connect()
