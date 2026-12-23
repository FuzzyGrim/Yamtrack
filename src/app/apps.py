from django.apps import AppConfig


class AppConfig(AppConfig):
    """Default app config."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "app"

    def ready(self):
        """Mark history written by a player webhook as live."""
        from simple_history.signals import (  # noqa: PLC0415
            pre_create_historical_record,
        )

        pre_create_historical_record.connect(mark_live, dispatch_uid="ml_mark_live")


def mark_live(sender, history_instance, **kwargs):  # noqa: ARG001
    """Say "live" when a webhook caused the change and nothing else said why."""
    from simple_history.models import HistoricalRecords  # noqa: PLC0415

    request = getattr(HistoricalRecords.context, "request", None)
    if (
        request is not None
        and request.path_info.startswith("/webhook/")
        and not history_instance.history_change_reason
    ):
        history_instance.history_change_reason = "live"
