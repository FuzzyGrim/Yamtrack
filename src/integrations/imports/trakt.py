import json
import logging
import re
import zipfile
from collections import defaultdict

import requests
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django_celery_beat.models import PeriodicTask

import app
from app import helpers as app_helpers
from app.models import MediaTypes, Sources, Status
from app.providers import services
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError

logger = logging.getLogger(__name__)

TRAKT_API_BASE_URL = "https://api.trakt.tv"
BULK_PAGE_SIZE = 1000

# The archive is expanded in the worker, so cap how much it may hold uncompressed.
MAX_EXPORT_UNCOMPRESSED_BYTES = 100 * 1024 * 1024

# Username used when the archive has no readable user-profile.json.
EXPORT_FALLBACK_USERNAME = "Trakt User"

# Convert Trakt API endpoints to the corresponding export file(s) that contain the data.
ENDPOINTS_TO_FILES = {
    "/history": ("watched-history",),
    "/watchlist": ("lists-watchlist",),
    "/ratings": (
        "ratings-movies",
        "ratings-shows",
        "ratings-seasons",
        "ratings-episodes",
    ),
    "/comments": (
        "comments-movies",
        "comments-shows",
        "comments-seasons",
        "comments-episodes",
    ),
}


def handle_oauth_callback(request, redirect_uri=None):
    """View for getting the Trakt OAuth2 token."""
    code = request.GET["code"]

    url = "https://api.trakt.tv/oauth/token"
    redirect_uri = redirect_uri or app_helpers.build_absolute_app_url(
        request,
        reverse("import_trakt_private"),
    )

    params = {
        "client_id": settings.TRAKT_API,
        "client_secret": settings.TRAKT_API_SECRET,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }

    try:
        token_response = app.providers.services.api_request(
            "TRAKT",
            "POST",
            url,
            params=params,
        )
    except services.ProviderAPIError as error:
        if error.status_code == requests.codes.unauthorized:
            msg = _("Invalid Trakt secret key.")
            raise MediaImportError(msg) from error
        raise

    return {
        "refresh_token": token_response["refresh_token"],
        "username": get_username_from_oauth(token_response["access_token"]),
    }


def get_username_from_oauth(access_token):
    """View for getting the Trakt OAuth2 username."""
    url = "https://api.trakt.tv/users/me"

    headers = {
        "Content-Type": "application/json",
        "trakt-api-version": "2",
        "trakt-api-key": settings.TRAKT_API,
        "Authorization": f"Bearer {access_token}",
    }

    try:
        request = app.providers.services.api_request(
            "TRAKT",
            "GET",
            url,
            headers=headers,
        )
    except services.ProviderAPIError as error:
        if error.status_code == requests.codes.unauthorized:
            msg = _("Invalid Trakt secret key.")
            raise MediaImportError(msg) from error
        raise

    return request["username"]


def get_access_token(encrypted_refresh_token, redirect_uri=None):
    """Get access token from encrypted refresh token."""
    url = "https://api.trakt.tv/oauth/token"

    decrypted_token = helpers.decrypt(encrypted_refresh_token)
    redirect_uri = redirect_uri or app_helpers.build_absolute_app_url(
        None,
        reverse("import_trakt_private"),
    )

    params = {
        "client_id": settings.TRAKT_API,
        "client_secret": settings.TRAKT_API_SECRET,
        "refresh_token": decrypted_token,
        "grant_type": "refresh_token",
    }
    if redirect_uri:
        params["redirect_uri"] = redirect_uri

    try:
        request = app.providers.services.api_request(
            "TRAKT",
            "POST",
            url,
            params=params,
        )
    except services.ProviderAPIError as error:
        if error.status_code == requests.codes.unauthorized:
            msg = _("Invalid Trakt secret key.")
            raise MediaImportError(msg) from error
        raise

    # refresh tokens are one time use only
    update_refresh_token(encrypted_refresh_token, request["refresh_token"])
    return request["access_token"]


def update_refresh_token(old_token, new_token):
    """Update the refresh token in periodic tasks."""
    periodic_task = PeriodicTask.objects.filter(
        task="Import from Trakt",
        kwargs__contains=f'"token": "{old_token}"',
    ).first()

    if periodic_task:
        task_kwargs = json.loads(periodic_task.kwargs)
        task_kwargs["token"] = helpers.encrypt(new_token)
        periodic_task.kwargs = json.dumps(task_kwargs)
        periodic_task.save()


def importer(token, user, mode, username=None, redirect_uri=None, file=None):
    """Import the user's data from Trakt.

    Can import using OAuth (token provided), public username, or an export archive
    downloaded from the Trakt website.

    Args:
        token (str, optional): Encrypted OAuth2 refresh token if using OAuth else None
        user: Django user object to import data for
        mode (str): Import mode ("new" or "overwrite")
        username (str, optional): Trakt username if using API import else None
        redirect_uri (str, optional): OAuth2 redirect URI if using OAuth else None
        file (File, optional): Uploaded Trakt export archive else None
    """
    if file:
        trakt_importer = TraktExportImporter(file, user, mode)
    else:
        trakt_importer = TraktImporter(
            username,
            user,
            mode,
            refresh_token=token,
            redirect_uri=redirect_uri,
        )

    return trakt_importer.import_data()


class TraktImporter:
    """Class to handle importing user data from Trakt."""

    def __init__(self, username, user, mode, refresh_token=None, redirect_uri=None):
        """Initialize the importer with user details and mode.

        Args:
            username (str): Trakt username to import from
            user: Django user object to import data for
            mode (str): Import mode ("new" or "overwrite")
            refresh_token (str, optional): Encrypted OAuth2 refresh token if
                using OAuth, None for public import
        """
        self.username = username
        self.user = user
        self.mode = mode
        self.refresh_token = refresh_token
        self.redirect_uri = redirect_uri
        self.user_base_url = f"{TRAKT_API_BASE_URL}/users/{username}"
        self.warnings = []

        # TMDB IDs of the shows the user dropped in Trakt
        self.dropped_shows = set()

        # Track existing media to handle "new" mode correctly
        self.existing_media = helpers.get_existing_media(user)

        # Track existing seasons and watches to only add what is missing in "new" mode
        self.existing_seasons = {}
        self.existing_watches = {}
        if mode == "new":
            self.existing_seasons = helpers.get_existing_seasons(user)
            self.existing_watches = helpers.get_existing_watches(user)

        # Track existing media changed in "new" mode, by primary key
        self.to_update = defaultdict(dict)

        # Track media IDs to delete in overwrite mode
        self.to_delete = defaultdict(lambda: defaultdict(set))

        # Track bulk creation lists for each media type
        self.bulk_media = defaultdict(list)

        # Track media instances being created
        self.media_instances = defaultdict(lambda: defaultdict(list))

        logger.info(
            "Initialized Trakt importer for user %s with mode %s",
            username,
            mode,
        )

    def import_data(self):
        """Import all user data from Trakt."""
        self.process_history()
        self.process_watchlist()
        self.process_ratings()
        self.process_comments()
        self.process_dropped_shows()

        helpers.cleanup_existing_media(self.to_delete, self.user)
        helpers.bulk_create_media(self.bulk_media, self.user)
        helpers.bulk_update_media(
            self.to_update,
            helpers.EXISTING_MEDIA_UPDATE_FIELDS,
            self.user,
        )

        imported_counts = {
            media_type: len(media_list)
            for media_type, media_list in self.bulk_media.items()
        }
        deduplicated_messages = "\n".join(dict.fromkeys(self.warnings))

        return imported_counts, deduplicated_messages

    def _make_api_request(self, url):
        """Make a request to the Trakt API with proper headers."""
        headers = {
            "Content-Type": "application/json",
            "trakt-api-version": "2",
            "trakt-api-key": settings.TRAKT_API,
        }
        if self.refresh_token:
            try:
                # already made api_request before, so access_token is set
                headers["Authorization"] = f"Bearer {self.access_token}"
            except AttributeError:
                self.access_token = get_access_token(
                    self.refresh_token,
                    redirect_uri=self.redirect_uri,
                )
                headers["Authorization"] = f"Bearer {self.access_token}"
        return services.api_request(
            "TRAKT",
            "GET",
            url,
            headers=headers,
        )

    def _get_paginated_data(self, endpoint, item_type="items"):
        """Get paginated data from Trakt API."""
        page = 1
        all_data = []

        while True:
            url = f"{endpoint}?page={page}&limit={BULK_PAGE_SIZE}"

            try:
                page_data = self._make_api_request(url)
            except requests.exceptions.HTTPError as error:
                if error.response.status_code == requests.codes.not_found:
                    msg = _(
                        "User slug %(username)s not found. "
                        "User slug can be found in your Trakt profile URL."
                    ) % {"username": self.username}
                    raise MediaImportError(msg) from error

                if error.response.status_code == requests.codes.unauthorized:
                    msg = _("This account is set to private, use OAuth import instead.")
                    raise MediaImportError(msg) from error
                raise

            if not page_data:
                # We've reached the end of the data
                break

            all_data.extend(page_data)
            page += 1
            logger.info(
                "Retrieved page %s of %s for user %s (%s items)",
                page - 1,
                item_type,
                self.username,
                len(page_data),
            )

        logger.info(
            "Retrieved %s total %s for user %s",
            len(all_data),
            item_type,
            self.username,
        )
        return all_data

    def process_history(self):
        """Process watch history from Trakt."""
        logger.info("Importing watch history for user %s", self.username)
        history_endpoint = f"{self.user_base_url}/history"
        full_history = self._get_paginated_data(history_endpoint, "history entries")

        # Process in chronological order (oldest first)
        for entry in reversed(full_history):
            watched_at = entry["watched_at"]
            try:
                if entry["type"] == "movie":
                    logger.info(
                        "Processing movie %s watched at %s",
                        entry["movie"]["title"],
                        watched_at,
                    )
                    self.process_watched_movie(entry)
                elif entry["type"] == "episode":
                    logger.info(
                        "Processing episode %s S%sE%s watched at %s",
                        entry["show"]["title"],
                        entry["episode"]["season"],
                        entry["episode"]["number"],
                        watched_at,
                    )
                    self.process_watched_episode(entry)
            except Exception as e:
                msg = _("Error processing history entry: %(entry)s") % {"entry": entry}
                raise MediaImportUnexpectedError(msg) from e

    def process_dropped_shows(self):
        """Give the shows dropped in Trakt the dropped status in Yamtrack.

        Trakt keeps dropped shows in the authenticated user's hidden items, so
        the list is only readable with OAuth and the export archive has no file
        for it. A dropped show is in progress in Trakt as well, so the status is
        applied after the watch history.
        """
        if not self.refresh_token:
            return

        logger.info("Importing dropped shows for user %s", self.username)
        dropped_endpoint = f"{self.user_base_url}/hidden/dropped"
        dropped_shows = self._get_paginated_data(dropped_endpoint, "dropped shows")

        for entry in dropped_shows:
            tmdb_id = self._get_tmdb_id(entry.get("show") or entry)
            if tmdb_id:
                self.dropped_shows.add(tmdb_id)

        self._apply_dropped_status()

    def _apply_dropped_status(self):
        """Drop the shows from Trakt and their seasons left in progress.

        Only statuses given by an import are replaced: media paused or dropped
        in Yamtrack, and shows tracked there with a status of their own, keep it.
        """
        if not self.dropped_shows:
            return

        replaced = {
            Status.PLANNING.value,
            Status.IN_PROGRESS.value,
            Status.COMPLETED.value,
        }

        # Media created by this import is not saved yet
        for tmdb_id in self.dropped_shows:
            for tv_obj in self.media_instances[MediaTypes.TV.value].get(tmdb_id, []):
                if tv_obj.status in replaced:
                    tv_obj.status = Status.DROPPED.value

        for key, seasons in self.media_instances[MediaTypes.SEASON.value].items():
            tmdb_id, _season_number = key.split(":", 1)
            if tmdb_id not in self.dropped_shows:
                continue
            for season_obj in seasons:
                if season_obj.status == Status.IN_PROGRESS.value:
                    season_obj.status = Status.DROPPED.value

        # Existing media only changes in "new" mode, where the import keeps
        # what is already tracked in Yamtrack
        if self.mode != "new":
            return

        existing_tv = app.models.TV.objects.filter(
            user=self.user,
            item__source=Sources.TMDB.value,
            item__media_id__in=self.dropped_shows,
        )
        for tv_obj in existing_tv:
            if tv_obj.status not in replaced:
                continue
            tv_obj.status = Status.DROPPED.value
            self.to_update[MediaTypes.TV.value][tv_obj.pk] = tv_obj

        existing_seasons = app.models.Season.objects.filter(
            user=self.user,
            item__source=Sources.TMDB.value,
            item__media_id__in=self.dropped_shows,
            status=Status.IN_PROGRESS.value,
        )
        for season_obj in existing_seasons:
            season_obj.status = Status.DROPPED.value
            self.to_update[MediaTypes.SEASON.value][season_obj.pk] = season_obj

    def _get_date(self, date_str):
        """Parse a Trakt watched_at timestamp and strip seconds/microseconds."""
        return parse_datetime(date_str).replace(second=0, microsecond=0)

    def _get_tmdb_id(self, entry_data):
        """Extract TMDB ID from entry data."""
        if (
            "ids" in entry_data
            and "tmdb" in entry_data["ids"]
            and entry_data["ids"]["tmdb"]
        ):
            return str(entry_data["ids"]["tmdb"])

        self.warnings.append(
            _("%(title)s: No %(source)s ID found.")
            % {
                "title": entry_data["title"],
                "source": Sources.TMDB.label,
            }
        )
        return None

    def _get_existing(self, media_type, tmdb_id, season_number=None):
        """Get the media already in Yamtrack, only tracked in "new" mode."""
        if self.mode != "new":
            return None

        if media_type == MediaTypes.SEASON.value:
            return self.existing_seasons.get(
                (Sources.TMDB.value, tmdb_id, season_number),
            )

        return self.existing_media[media_type][Sources.TMDB.value].get(tmdb_id)

    def _should_process_watch(
        self,
        media_type,
        tmdb_id,
        end_date,
        season_number=None,
        episode_number=None,
    ):
        """Determine if a movie or episode watch should be processed based on mode."""
        parent_type = (
            MediaTypes.TV.value
            if media_type == MediaTypes.EPISODE.value
            else media_type
        )

        # Existing media only gets the watches it is missing
        if self._get_existing(parent_type, tmdb_id):
            watch_key = helpers.get_watch_key(
                media_type,
                Sources.TMDB.value,
                tmdb_id,
                season_number,
                episode_number,
            )
            return not helpers.is_existing_watch(
                self.existing_watches,
                watch_key,
                end_date,
            )

        return helpers.should_process_media(
            self.existing_media,
            self.to_delete,
            parent_type,
            Sources.TMDB.value,
            tmdb_id,
            self.mode,
        )

    def _reopen_status(self, media_type, media):
        """Move completed existing media back to in progress."""
        if helpers.reopen_status(media):
            self.to_update[media_type][media.pk] = media

    def _set_status(self, media_type, media, status):
        """Set the status, only moving existing media forward."""
        if media.pk is None:
            media.status = status
        elif helpers.advance_status(media, status):
            self.to_update[media_type][media.pk] = media

    def _get_metadata(self, media_type, tmdb_id, title, season_number=None):
        """Get metadata for a media item."""
        try:
            kwargs = {}
            if season_number is not None:
                kwargs["season_numbers"] = [season_number]

            return services.get_media_metadata(
                media_type,
                tmdb_id,
                Sources.TMDB.value,
                **kwargs,
            )
        except services.ProviderAPIError as error:
            if error.status_code == requests.codes.not_found:
                if media_type == MediaTypes.SEASON.value:
                    title = f"{title} S{season_number}"
                self.warnings.append(
                    _("%(title)s: not found in %(source)s with ID %(tmdb_id)s.")
                    % {
                        "title": title,
                        "source": Sources.TMDB.label,
                        "tmdb_id": tmdb_id,
                    }
                )
                return None
            raise

    def _get_or_create_item(
        self,
        media_type,
        tmdb_id,
        metadata,
        season_number=None,
        episode_number=None,
    ):
        """Get or create an item in the database."""
        item_kwargs = {
            "media_id": tmdb_id,
            "source": Sources.TMDB.value,
            "media_type": media_type,
        }

        if season_number is not None:
            item_kwargs["season_number"] = season_number

        if episode_number is not None:
            item_kwargs["episode_number"] = episode_number

        defaults = {
            "title": metadata["title"],
            "image": metadata["image"],
        }

        item, _created = app.models.Item.objects.get_or_create(
            **item_kwargs,
            defaults=defaults,
        )

        return item

    def process_watched_movie(self, entry):
        """Process a single movie watch event."""
        movie = entry["movie"]
        tmdb_id = self._get_tmdb_id(movie)
        if not tmdb_id:
            return

        watched_at = entry["watched_at"]
        end_date = self._get_date(watched_at)

        # Check if we should process this movie based on mode
        if not self._should_process_watch(MediaTypes.MOVIE.value, tmdb_id, end_date):
            return

        # Complete the unwatched movie instead of adding another one
        existing_movie = self._get_existing(MediaTypes.MOVIE.value, tmdb_id)
        if (
            existing_movie
            and existing_movie.end_date is None
            and helpers.advance_status(existing_movie, Status.COMPLETED.value)
        ):
            existing_movie.end_date = end_date
            existing_movie.progress = 1
            existing_movie.progressed_at = timezone.now()
            self.to_update[MediaTypes.MOVIE.value][existing_movie.pk] = existing_movie
            return

        metadata = self._get_metadata(MediaTypes.MOVIE.value, tmdb_id, movie["title"])
        if not metadata:
            return

        item = self._get_or_create_item(MediaTypes.MOVIE.value, tmdb_id, metadata)

        key = f"{tmdb_id}"

        movie_obj = app.models.Movie(
            item=item,
            user=self.user,
            end_date=end_date,
            status=Status.COMPLETED.value,
            progress=1,
        )
        movie_obj._history_date = parse_datetime(watched_at)

        self.media_instances[MediaTypes.MOVIE.value][key].append(movie_obj)
        self.bulk_media[MediaTypes.MOVIE.value].append(movie_obj)

    def _get_episode_image(self, episode_number, season_metadata):
        """Extract episode image URL from season metadata."""
        for episode in season_metadata["episodes"]:
            if episode["episode_number"] == episode_number:
                if episode.get("still_path"):
                    return f"https://image.tmdb.org/t/p/w500{episode['still_path']}"
                break
        return settings.IMG_NONE

    def process_watched_episode(self, entry):
        """Process a single episode watch event."""
        show = entry["show"]
        tmdb_id = self._get_tmdb_id(show)
        if not tmdb_id:
            return

        # Extract episode data
        season_number = entry["episode"]["season"]
        episode_number = entry["episode"]["number"]
        watched_at = entry["watched_at"]
        end_date = self._get_date(watched_at)

        # Check if we should process this episode based on mode
        if not self._should_process_watch(
            MediaTypes.EPISODE.value,
            tmdb_id,
            end_date,
            season_number,
            episode_number,
        ):
            return

        # Get TV metadata
        tv_metadata = self._get_metadata(MediaTypes.TV.value, tmdb_id, show["title"])
        if not tv_metadata:
            return

        # Get Season metadata
        season_metadata = self._get_metadata(
            MediaTypes.SEASON.value,
            tmdb_id,
            show["title"],
            season_number,
        )
        if not season_metadata:
            return

        # Validate episode number exists in TMDB
        episode_exists = any(
            ep["episode_number"] == episode_number for ep in season_metadata["episodes"]
        )

        if not episode_exists:
            item_identifier = f"{show['title']} S{season_number}E{episode_number}"
            self.warnings.append(
                _("%(item_identifier)s: not found in %(source)s with ID %(tmdb_id)s.")
                % {
                    "item_identifier": item_identifier,
                    "source": Sources.TMDB.label,
                    "tmdb_id": tmdb_id,
                }
            )
            return

        episode_image = self._get_episode_image(episode_number, season_metadata)

        # An episode watched for the first time reopens its completed show
        watch_key = helpers.get_watch_key(
            MediaTypes.EPISODE.value,
            Sources.TMDB.value,
            tmdb_id,
            season_number,
            episode_number,
        )
        first_watch = watch_key not in self.existing_watches

        # Create or get TV show
        tv_obj = self._get_watched_tv(
            tmdb_id,
            tv_metadata,
            watched_at,
            first_watch=first_watch,
        )

        # Create or get Season
        season_obj = self._get_watched_season(
            tmdb_id,
            season_number,
            season_metadata,
            tv_obj,
            watched_at,
            first_watch=first_watch,
        )

        # Create Episode item and object
        episode_metadata = {
            "title": tv_metadata["title"],
            "image": episode_image,
        }
        episode_item = self._get_or_create_item(
            MediaTypes.EPISODE.value,
            tmdb_id,
            episode_metadata,
            season_number,
            episode_number,
        )

        ep_key = f"{tmdb_id}:{season_number}:{episode_number}"

        episode_obj = app.models.Episode(
            item=episode_item,
            related_season=season_obj,
            end_date=end_date,
        )
        episode_obj._history_date = parse_datetime(watched_at)
        self.media_instances[MediaTypes.EPISODE.value][ep_key].append(episode_obj)
        self.bulk_media[MediaTypes.EPISODE.value].append(episode_obj)

        # Update status if this is the last episode
        self._update_completion_status(
            season_obj,
            tv_obj,
            season_number,
            episode_number,
            season_metadata,
            tv_metadata,
        )

    def _get_watched_tv(self, tmdb_id, tv_metadata, watched_at, *, first_watch):
        """Get or create the TV object of a watched episode."""
        existing_tv = self._get_existing(MediaTypes.TV.value, tmdb_id)
        if existing_tv:
            if first_watch:
                self._reopen_status(MediaTypes.TV.value, existing_tv)
            self._set_status(
                MediaTypes.TV.value,
                existing_tv,
                Status.IN_PROGRESS.value,
            )
            return existing_tv

        tv_item = self._get_or_create_item(MediaTypes.TV.value, tmdb_id, tv_metadata)
        tv_key = f"{tmdb_id}"

        if tv_key not in self.media_instances[MediaTypes.TV.value]:
            tv_obj = app.models.TV(
                item=tv_item,
                user=self.user,
                status=Status.IN_PROGRESS.value,
            )
            tv_obj._history_date = parse_datetime(watched_at)
            self.bulk_media[MediaTypes.TV.value].append(tv_obj)
            self.media_instances[MediaTypes.TV.value][tv_key] = [tv_obj]
        else:
            tv_obj = self.media_instances[MediaTypes.TV.value][tv_key][0]
        return tv_obj

    def _get_watched_season(
        self,
        tmdb_id,
        season_number,
        season_metadata,
        tv_obj,
        watched_at,
        *,
        first_watch,
    ):
        """Get or create the Season object of a watched episode."""
        existing_season = self._get_existing(
            MediaTypes.SEASON.value,
            tmdb_id,
            season_number,
        )
        if existing_season:
            if first_watch:
                self._reopen_status(MediaTypes.SEASON.value, existing_season)
            self._set_status(
                MediaTypes.SEASON.value,
                existing_season,
                Status.IN_PROGRESS.value,
            )
            return existing_season

        season_item = self._get_or_create_item(
            MediaTypes.SEASON.value,
            tmdb_id,
            season_metadata,
            season_number,
        )

        season_key = f"{tmdb_id}:{season_number}"
        if season_key not in self.media_instances[MediaTypes.SEASON.value]:
            season_obj = app.models.Season(
                item=season_item,
                user=self.user,
                related_tv=tv_obj,
                status=Status.IN_PROGRESS.value,
            )
            season_obj._history_date = parse_datetime(watched_at)
            self.bulk_media[MediaTypes.SEASON.value].append(season_obj)
            self.media_instances[MediaTypes.SEASON.value][season_key] = [season_obj]
        else:
            season_obj = self.media_instances[MediaTypes.SEASON.value][season_key][0]
        return season_obj

    def _update_completion_status(
        self,
        season_obj,
        tv_obj,
        season_number,
        episode_number,
        season_metadata,
        tv_metadata,
    ):
        """Update completion status for season and TV show if applicable."""
        max_progress = season_metadata.get("max_progress")
        if not max_progress or episode_number < max_progress:
            return

        self._set_status(
            MediaTypes.SEASON.value,
            season_obj,
            Status.COMPLETED.value,
        )

        last_season = tv_metadata.get("last_episode_season")
        if last_season and last_season == season_number:
            self._set_status(MediaTypes.TV.value, tv_obj, Status.COMPLETED.value)

    def process_watchlist(self):
        """Process watchlist from Trakt."""
        logger.info("Importing watchlist for user %s", self.username)
        watchlist_endpoint = f"{self.user_base_url}/watchlist"
        watchlist_data = self._make_api_request(watchlist_endpoint)

        for entry in watchlist_data:
            try:
                self._process_generic_entry(
                    entry,
                    "watchlist",
                    {"status": Status.PLANNING.value},
                )
            except Exception as e:
                msg = _("Error processing watchlist entry: %(entry)s") % {
                    "entry": entry
                }
                raise MediaImportUnexpectedError(msg) from e

    def process_ratings(self):
        """Process ratings from Trakt."""
        logger.info("Importing ratings for user %s", self.username)
        ratings_endpoint = f"{self.user_base_url}/ratings"
        ratings_data = self._make_api_request(ratings_endpoint)

        for entry in ratings_data:
            try:
                self._process_generic_entry(
                    entry,
                    "rating",
                    {"score": entry["rating"]},
                )
            except Exception as e:
                msg = _("Error processing rating entry: %(entry)s") % {"entry": entry}
                raise MediaImportUnexpectedError(msg) from e

    def process_comments(self):
        """Process comments from Trakt."""
        logger.info("Importing comments for user %s", self.username)
        comments_endpoint = f"{self.user_base_url}/comments"
        full_comments = self._get_paginated_data(comments_endpoint, "comments")

        for entry in full_comments:
            try:
                self._process_generic_entry(
                    entry,
                    "comment",
                    {"notes": entry["comment"]["comment"]},
                )
            except Exception as e:
                msg = _("Error processing comment entry: %(entry)s") % {"entry": entry}
                raise MediaImportUnexpectedError(msg) from e

    def _process_generic_entry(self, entry, entry_type, attribute_updates):
        """Process a generic entry (watchlist, rating, or comment)."""
        if entry["type"] == "movie":
            logger.info(
                "Processing movie %s for %s",
                entry["movie"]["title"],
                entry_type,
            )
            # Movies with Completed status (from ratings and comments)
            # should have progress=1
            status = attribute_updates.get("status", Status.COMPLETED.value)
            if status == Status.COMPLETED.value:
                attribute_updates["progress"] = 1

            self._process_media_item(
                entry,
                entry["movie"],
                MediaTypes.MOVIE.value,
                app.models.Movie,
                attribute_updates,
            )
        elif entry["type"] == "show":
            logger.info(
                "Processing show %s for %s",
                entry["show"]["title"],
                entry_type,
            )
            self._process_media_item(
                entry,
                entry["show"],
                MediaTypes.TV.value,
                app.models.TV,
                attribute_updates,
            )
        elif entry["type"] == "season":
            logger.info(
                "Processing season %s S%s for %s",
                entry["show"]["title"],
                entry["season"]["number"],
                entry_type,
            )
            self._process_media_item(
                entry,
                entry["show"],
                MediaTypes.SEASON.value,
                app.models.Season,
                attribute_updates,
                entry["season"]["number"],
            )

    def _process_media_item(
        self,
        entry,
        media_data,
        media_type,
        model_class,
        defaults,
        season_number=None,
    ):
        """Process media items for watchlist, ratings, and comments."""
        tmdb_id = self._get_tmdb_id(media_data)
        if not tmdb_id:
            return

        key = f"{tmdb_id}"
        if media_type == MediaTypes.SEASON.value:
            key = f"{key}:{season_number}"

        # Existing media only gets the score and notes it is missing
        existing = self._get_existing(media_type, tmdb_id, season_number)
        if existing:
            self._sync_existing(media_type, key, existing, defaults)
            return

        # A new season of an existing show is added to it
        parent_type = (
            MediaTypes.TV.value if media_type == MediaTypes.SEASON.value else media_type
        )
        parent_exists = self._get_existing(parent_type, tmdb_id) is not None
        if not parent_exists and not helpers.should_process_media(
            self.existing_media,
            self.to_delete,
            parent_type,
            Sources.TMDB.value,
            tmdb_id,
            self.mode,
        ):
            return

        metadata = self._get_metadata(
            media_type,
            tmdb_id,
            media_data["title"],
            season_number,
        )
        if not metadata:
            return

        updated_at = parse_datetime(
            entry.get("listed_at")
            or entry.get("rated_at")
            or entry["comment"].get("updated_at"),
        )

        if media_type == MediaTypes.SEASON.value:
            tv_obj = self._get_tv_obj(tmdb_id, media_data, updated_at)
            if not tv_obj:
                return
            defaults["related_tv"] = tv_obj

        item = self._get_or_create_item(media_type, tmdb_id, metadata, season_number)

        if key in self.media_instances[media_type]:
            self._update_instance(media_type, key, defaults)
        else:
            media_obj = model_class(
                item=item,
                user=self.user,
                **defaults,
            )
            media_obj._history_date = updated_at
            self.bulk_media[media_type].append(media_obj)
            self.media_instances[media_type][key] = [media_obj]

    def _sync_existing(self, media_type, key, existing, defaults):
        """Fill the missing score and notes of existing media."""
        if helpers.fill_empty_fields(existing, defaults):
            self.to_update[media_type][existing.pk] = existing

        # Watches of the existing media added by this import
        if key in self.media_instances[media_type]:
            self._update_instance(media_type, key, defaults)

    def _get_tv_obj(self, tmdb_id, media_data, updated_at):
        """Get or create a TV object for the given season."""
        existing_tv = self._get_existing(MediaTypes.TV.value, tmdb_id)
        if existing_tv:
            return existing_tv

        tv_metadata = self._get_metadata(
            MediaTypes.TV.value,
            tmdb_id,
            media_data["title"],
        )
        if not tv_metadata:
            return None

        tv_item = self._get_or_create_item(
            MediaTypes.TV.value,
            tmdb_id,
            tv_metadata,
        )

        tv_key = f"{tmdb_id}"

        # Create or get the TV object
        if tv_key in self.media_instances[MediaTypes.TV.value]:
            tv_obj = self.media_instances[MediaTypes.TV.value][tv_key][0]
        else:
            tv_obj = app.models.TV(
                item=tv_item,
                user=self.user,
                status=Status.IN_PROGRESS.value,
            )
            tv_obj._history_date = updated_at
            self.bulk_media[MediaTypes.TV.value].append(tv_obj)
            self.media_instances[MediaTypes.TV.value][tv_key] = [tv_obj]
        return tv_obj

    def _update_instance(self, media_type, key, defaults):
        """Update the instance with new attributes."""
        for media_obj in self.media_instances[media_type][key]:
            for attr, value in defaults.items():
                setattr(media_obj, attr, value)


class TraktExportImporter(TraktImporter):
    """Run the standard Trakt import against an export archive instead of the API."""

    def __init__(self, file, user, mode):
        """Initialize from a Trakt export archive."""
        # The archive appends to this list while files are read during the import,
        # so it is shared with the importer instead of being merged afterwards.
        warnings = []
        self.export_archive = TraktArchiveManager(file, warnings)

        user_profile = self.export_archive.parse_json("user-profile")
        username = (
            user_profile.get("username")
            if isinstance(user_profile, dict)
            else EXPORT_FALLBACK_USERNAME
        )

        super().__init__(username or EXPORT_FALLBACK_USERNAME, user, mode)
        self.warnings = warnings

    def _make_api_request(self, url):
        """Read from the export archive instead of making API calls."""
        return self._get_paginated_data(url)

    def _get_paginated_data(self, endpoint, item_type="items"):
        """Read the export files matching the endpoint."""
        relative_filepath = endpoint.removeprefix(self.user_base_url)
        prefixes = ENDPOINTS_TO_FILES.get(relative_filepath)

        if prefixes is None:
            logger.warning("No Trakt export file mapped for endpoint %s", endpoint)
            return []

        # Read the JSON files from the export archive and concatenate their contents.
        entries = self.export_archive.load(*prefixes)
        logger.info(
            "Retrieved %s total %s for user %s from export archive",
            len(entries),
            item_type,
            self.username,
        )
        return entries


class TraktArchiveManager:
    """Class to manage a Trakt export archive."""

    def __init__(self, file, warnings=None):
        """Open the archive and index its JSON files.

        Args:
            file: Uploaded export archive, or any file-like object
            warnings (list, optional): List to append read warnings to
        """
        try:
            self.zipfile = zipfile.ZipFile(file)
        except zipfile.BadZipFile as e:
            msg = _("The uploaded file is not a valid Trakt export archive.")
            raise MediaImportError(msg) from e

        self.warnings = warnings if warnings is not None else []

        # Map each JSON base name to its full path inside the archive, so archives
        # that keep the export in a subdirectory can still be read.
        self._files = {}

        uncompressed_size = 0

        # Check the uncompressed size of the archive to avoid memory issues.
        # file_size is what the archive declares, so this is a guard against
        # oversized exports rather than against deliberately crafted archives.
        for info in self.zipfile.infolist():
            if info.is_dir():
                continue
            uncompressed_size += info.file_size
            if uncompressed_size > MAX_EXPORT_UNCOMPRESSED_BYTES:
                msg = _("The uncompressed Trakt export archive is too large to import.")
                raise MediaImportError(msg)

            name = info.filename.rsplit("/", 1)[-1]
            if not name.lower().endswith(".json"):
                continue
            # Store the base name without the .json suffix for easier matching.
            self._files.setdefault(name[: -len(".json")], info.filename)

        if not self._recognized_export():
            msg = _(
                "The uploaded archive does not contain any Trakt export data. "
                "Upload the ZIP file downloaded from the Trakt website.",
            )
            raise MediaImportError(msg)

    def _recognized_export(self):
        """Check whether the archive holds at least one known export file."""
        if "user-profile" in self._files:
            return True

        return any(
            self._match_names(prefix)
            for prefixes in ENDPOINTS_TO_FILES.values()
            for prefix in prefixes
        )

    def parse_json(self, base_name):
        """Read a JSON file from the archive, returning None when unavailable."""
        filename = self._files.get(base_name)
        if filename is None:
            return None

        try:
            return json.loads(self.zipfile.read(filename))
        except (KeyError, OSError, json.JSONDecodeError, UnicodeDecodeError):
            logger.exception("Trakt export file %s could not be read", filename)
            self.warnings.append(f"{base_name}.json: could not be read, skipped.")
            return None

    def load(self, *prefixes):
        """Concatenate every file into a single list, sorted by page number."""
        entries = []
        for prefix in prefixes:
            for base_name in self._match_names(prefix):
                page = self.parse_json(base_name)
                if page is None:
                    # parse_json already recorded why the file was skipped.
                    continue
                if isinstance(page, list):
                    entries.extend(page)
                else:
                    self.warnings.append(
                        f"{base_name}.json: unexpected contents, skipped."
                    )
        return entries

    def _match_names(self, prefix):
        """Return base names for prefixes by page."""
        names = []
        if prefix in self._files:
            names.append(prefix)

        pages = {}
        page_pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
        for base_name in self._files:
            match = page_pattern.match(base_name)
            if match:
                pages[int(match.group(1))] = base_name

        # Trakt splits large sections into pages numbered contiguously from 1, e.g.
        # watched-history-1.json. Only following that run keeps a custom list such as
        # lists-watchlist-2025 from being read as a page of lists-watchlist.
        page = 1
        while page in pages:
            names.append(pages[page])
            page += 1

        return names
