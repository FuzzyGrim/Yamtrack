"""Gameplay app: play modes, runs, identities, rank snapshots, achievements."""

from django.apps import AppConfig


class GameplayConfig(AppConfig):
    """Register the gameplay app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "gameplay"
