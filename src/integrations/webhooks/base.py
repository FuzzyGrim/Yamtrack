import logging

from django.utils import timezone

from app.models import MediaTypes, Status
from app.providers import tvdb as tvdb_provider  # noqa: F401
from integrations.imports.helpers import AUTOMATIC, is_same_watch_date

from .anime import AnimeWebhookMixin
from .movie import MovieWebhookMixin
from .tv import TVWebhookMixin

logger = logging.getLogger(__name__)


class BaseWebhookProcessor(TVWebhookMixin, MovieWebhookMixin, AnimeWebhookMixin):
    """Base class for webhook processors."""

    MEDIA_TYPE_MAPPING = {
        "Episode": MediaTypes.TV.value,
        "Movie": MediaTypes.MOVIE.value,
    }

    watched_at = None  # set when an earlier play is recorded later

    def _now(self):
        """Return when the play being processed happened."""
        return (self.watched_at or timezone.now()).replace(second=0, microsecond=0)

    def _just_finished(self, instance):
        """Tell a second report of one play from a rewatch."""
        return instance.status == Status.COMPLETED.value and is_same_watch_date(
            instance.end_date, self._now()
        )

    def _corrected_since_play(self, instance):
        """Tell that you edited the entry after this earlier, replayed play."""
        return bool(self.watched_at) and (
            instance.history.filter(
                history_date__gt=self.watched_at, history_user__isnull=False
            )
            .exclude(history_change_reason__in=AUTOMATIC)
            .exists()
        )

    def process_payload(self, payload, user):
        """Process webhook payload."""
        raise NotImplementedError

    def _is_supported_event(self, event_type):
        """Check if event type is supported."""
        raise NotImplementedError

    def _is_played(self, payload):
        """Check if media is marked as played."""
        raise NotImplementedError

    def _is_unplayed(self, _payload):
        """Check if media is marked as unplayed."""
        return False

    def _extract_external_ids(self, payload):
        """Extract external IDs from payload."""
        raise NotImplementedError

    def _get_media_type(self, payload):
        """Get media type from payload."""
        raise NotImplementedError

    def _get_media_title(self, payload):
        """Get media title from payload."""
        raise NotImplementedError

    def _get_season_number(self, payload):
        """Get season number from payload."""
        raise NotImplementedError

    def _get_episode_number(self, payload):
        """Get episode number from payload."""
        raise NotImplementedError

    def _process_media(self, payload, user, ids):
        """Route processing based on media type."""
        media_type = self._get_media_type(payload)
        if not media_type:
            logger.debug("Ignoring unsupported media type")
            return

        title = self._get_media_title(payload)
        logger.info("Received webhook for %s: %s", media_type, title)

        if media_type == MediaTypes.TV.value:
            self._process_tv(payload, user, ids)
        elif media_type == MediaTypes.MOVIE.value:
            self._process_movie(payload, user, ids)

    def _get_current_instance(self, model, media_id, source, media_type, user):
        """Return the newest tracked media instance without creating metadata."""
        return (
            model.objects.filter(
                item__media_id=media_id,
                item__source=source,
                item__media_type=media_type,
                user=user,
            )
            .order_by("-created_at")
            .first()
        )

    def _delete_media_instance(self, current_instance, media_label):
        """Delete an existing media instance for an unplayed event."""
        if not current_instance:
            logger.debug("%s marked as unplayed but no instance exists", media_label)
            return

        item = current_instance.item
        current_instance.delete()
        logger.info("Marked existing %s instance as unplayed: %s", media_label, item)
