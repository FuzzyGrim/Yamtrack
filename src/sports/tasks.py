"""Background jobs for sports."""

from config.jobs import shared_task


@shared_task(name="Sync fixtures")
def sync_fixtures():
    """Pull fixtures and results for followed leagues and teams."""
    from sports import fixtures  # noqa: PLC0415

    return fixtures.sync()


@shared_task(name="Fixture alerts")
def fixture_alerts():
    """Tell users with daily digests on about followed fixtures of the next day."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    from sports import services  # noqa: PLC0415

    users = get_user_model().objects.filter(daily_digest_enabled=True, is_active=True)
    return services.send_fixture_alerts(users.exclude(notification_urls=""))
