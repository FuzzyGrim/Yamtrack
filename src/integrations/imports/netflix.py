import logging
import re
from collections import defaultdict
from csv import DictReader
from dataclasses import dataclass
from datetime import datetime
from io import StringIO

from django.apps import apps
from django.utils import timezone
from django.utils.translation import gettext as _

import app.forms
from app.models import MediaTypes, Sources, Status
from app.providers.services import ProviderAPIError
from app.providers.tmdb import get_image_url
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError

logger = logging.getLogger(__name__)


@dataclass
class TMDBInfo:
    """Data container for hierarchical media information retrieved from TMDB."""

    media_id: str
    season_cover: str
    num_episodes: int
    episode_number: int
    episode_cover: str


def importer(file, user, mode):
    """Import media from CSV file using the class-based importer."""
    csv_importer = NetflixImporter(file, user, mode)
    return csv_importer.import_data()


def _parse_date(date_str):
    if not date_str:
        return None

    try:
        date = datetime.strptime(date_str.strip(), "%m/%d/%y").astimezone()
    except ValueError:
        logger.warning("Could not parse date: %s", date_str)
        return None

    return date.replace(
        hour=0,
        minute=0,
        second=0,
    )


def _normalize_title(title):
    """Return the title without the case and punctuation that differ in TMDB."""
    return re.sub(r"\W+", " ", title).strip().casefold()


def _find_movie(results, title, watched_at):
    """Return the movie of the search results the title refers to.

    Remakes share their title, so the first match is used as TMDB sorts the
    results by relevance, leaving out the ones released after the watch date.
    """
    if len(results) == 1:
        return results[0]

    return next(
        (
            movie
            for movie in results
            if _normalize_title(movie["title"]) == _normalize_title(title)
            and not (
                watched_at
                and movie["release_year"]
                and movie["release_year"] > watched_at.year
            )
        ),
        None,
    )


def _is_same_day(date, other_date):
    """Return whether two watches are of the same day, Netflix has no times."""
    if date is None or other_date is None:
        return date == other_date
    return timezone.localdate(date) == timezone.localdate(other_date)


def _season_completion_status(watched_episodes, num_episodes):
    """Return the status of a season from the episode numbers watched."""
    # Rewatched episodes have one entry per watch, but only count once
    if len(set(watched_episodes)) < num_episodes:
        return Status.IN_PROGRESS.value
    return Status.COMPLETED.value


def _series_completion_status(num_seasons, season_statuses):
    """Return the status of a show from the statuses of its seasons."""
    if list(season_statuses).count(Status.COMPLETED.value) < num_seasons:
        return Status.IN_PROGRESS.value
    return Status.COMPLETED.value


class NetflixImporter:
    """Class to handle importing Netflix watch history from CSV files."""

    def __init__(self, file, user, mode):
        """Initialize the importer with file, user, and mode.

        Args:
            file: Uploaded CSV file object
            user: Django user object to import data for
            mode (str): Import mode ("new" or "overwrite")
        """
        self.file = file
        self.user = user
        self.mode = mode
        self.warnings = []

        # Track existing media for "new" mode
        self.existing_media = helpers.get_existing_media(user)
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

        # map for TMDb show IDs to avoid repeated lookups
        self.series_title_id_map = defaultdict(list)

        # identified media by type and ID, as TMDB reuses IDs between movies and shows
        self.identified_media = {}

        logger.info(
            "Initialized Netflix watch history CSV importer for user %s with mode %s",
            user.username,
            mode,
        )

    def import_data(self):
        """Import all Netflix watch history data from the CSV file."""
        try:
            decoded_file = self.file.read().decode("utf-8-sig")
        except UnicodeDecodeError as e:
            msg = _("Invalid file format. Please upload a CSV file.")
            raise MediaImportError(msg) from e

        reader = DictReader(StringIO(decoded_file, newline=""))

        # match netflix watch history to exact TMDB entries
        for row in reader:
            try:
                self._map_title_to_tmdb_id(row)
            except ProviderAPIError as error:
                logger.warning(
                    "Error processing Netflix entry: %s - %s",
                    row["Title"],
                    error,
                )
                error_msg = _("Error processing entry: %(description)s - %(error)s") % {
                    "description": row["Title"],
                    "error": error,
                }
                self.warnings.append(error_msg)
                continue
            except Exception as error:
                error_msg = _("Error processing entry: %(row)s") % {"row": row}
                raise MediaImportUnexpectedError(error_msg) from error

        # process identified media
        for (_media_type, media_id), media in self.identified_media.items():
            try:
                self._process_identified_media(media_id, media)
            except Exception as error:
                logger.exception("Error processing Netflix entry: %s", media)
                self.warnings.append(
                    _("Error processing entry: %(description)s - %(error)s")
                    % {"description": media["title"], "error": error}
                )

        helpers.cleanup_existing_media(self.to_delete, self.user)
        helpers.bulk_create_media(self.bulk_media, self.user)
        helpers.bulk_update_media(
            self.to_update,
            helpers.EXISTING_MEDIA_UPDATE_FIELDS,
            self.user,
        )

        deduplicated_messages = "\n".join(self.warnings)

        imported_counts = {
            media_type: len(media_list)
            for media_type, media_list in self.bulk_media.items()
        }

        return imported_counts, deduplicated_messages

    def _map_title_to_tmdb_id(self, row):
        title_string = row.get("Title", "").strip()
        date = row.get("Date", "").strip()

        if title_string.startswith(":"):
            # handles the case ": episode title"
            # no information available because it was deleted from Netflix
            self.warnings.append(
                _("'%(title)s, %(date)s' information removed by Netflix")
                % {"title": title_string, "date": date}
            )
            return

        regex_match = re.search(
            r"^(?P<show>.+?):\s*Season\s*(?P<season>\d+):\s*(?P<title>.*)$",
            title_string,
        )

        if regex_match:
            # handles the case "show: Season X: episode title"
            show, season_number, episode_name = regex_match.groups()
            self._create_tv_series_entry(show, int(season_number), episode_name, date)
            return

        # handles the case "movie title" or "show: episode title"
        results = app.providers.tmdb.search(MediaTypes.MOVIE.value, title_string, 1)[
            "results"
        ]
        movie = _find_movie(results, title_string, _parse_date(date))

        if movie:
            media_key = (MediaTypes.MOVIE.value, str(movie["media_id"]))
            if media_key not in self.identified_media:
                self.identified_media[media_key] = {
                    "title": movie["title"],
                    "date": date,
                    "media_type": MediaTypes.MOVIE,
                    "image": movie["image"],
                }

        elif ":" in title_string:
            # case no movie matches, potentially the "show: episode title" format
            show, episode_name = map(str.strip, title_string.split(":", 1))
            self._create_tv_series_entry(show, 1, episode_name, date)

        elif results:
            # case multiple movies found, but none with the same title
            self.warnings.append(
                _("'%(title)s' is ambiguous, multiple movies found. Watched %(date)s")
                % {"title": title_string, "date": date}
            )

        else:
            self.warnings.append(
                _("'%(title)s' could not identify movie. Watched on %(date)s")
                % {"title": title_string, "date": date}
            )

    def _create_tv_series_entry(self, title, season_number, episode_name, date):
        info = self._get_series_info_from_tmdb(title, season_number, episode_name)

        if not info:
            return

        media_key = (MediaTypes.TV.value, info.media_id)
        if media_key not in self.identified_media:
            series = app.providers.tmdb.tv(info.media_id)

            self.identified_media[media_key] = {
                "title": series["title"],
                "media_type": MediaTypes.TV,
                "image": series["image"],
                "number_of_seasons": series["details"]["seasons"],
                "seasons": [],
            }

        seasons_list = self.identified_media[media_key]["seasons"]
        season_entry = next(
            (s for s in seasons_list if s["season_number"] == season_number),
            None,
        )

        if not season_entry:
            season_entry = {
                "season_number": season_number,
                "image": info.season_cover,
                "number_of_episodes": info.num_episodes,
                "watched_episodes": [],
            }
            seasons_list.append(season_entry)

        season_entry["watched_episodes"].append(
            {
                "episode_number": info.episode_number,
                "image": info.episode_cover,
                "date": date,
            }
        )

    def _get_series_info_from_tmdb(
        self, series_title, season_number, episode_name
    ) -> TMDBInfo | None:
        if not self.series_title_id_map[series_title]:
            tmdb_response = app.providers.tmdb.search(
                MediaTypes.TV.value, series_title, 1
            )

            if len(tmdb_response["results"]) == 1:
                # Assume single match is correct, even if imperfect.
                self.series_title_id_map[series_title].append(
                    str(tmdb_response["results"][0]["media_id"])
                )
            else:
                for show in tmdb_response["results"]:
                    if show["title"] == series_title:
                        self.series_title_id_map[series_title].append(
                            str(show["media_id"])
                        )

        for media_id in self.series_title_id_map[series_title]:
            try:
                response = app.providers.tmdb.tv_with_seasons(media_id, [season_number])
            except ProviderAPIError as e:
                logger.warning(
                    "Error looking up season %s of %s, in TMDB: %s",
                    season_number,
                    media_id,
                    e,
                )
                continue

            season = response["season/" + str(season_number)]

            for episode in season["episodes"]:
                if episode["name"] == episode_name:
                    return TMDBInfo(
                        media_id=media_id,
                        season_cover=season["image"],
                        num_episodes=season["details"]["episodes"],
                        episode_number=episode["episode_number"],
                        episode_cover=get_image_url(episode["still_path"]),
                    )

        self.warnings.append(
            _("No exact match found: '%(episode)s' (%(show)s S%(season_number)s)")
            % {
                "episode": episode_name,
                "show": series_title,
                "season_number": season_number,
            }
        )
        return None

    def _get_existing(self, media_type, media_id):
        """Get the media already in Yamtrack, only tracked in "new" mode."""
        if self.mode != "new":
            return None

        return self.existing_media[media_type][Sources.TMDB.value].get(media_id)

    def _process_identified_media(self, media_id, media):
        media_type = media["media_type"].value
        existing = self._get_existing(media_type, media_id)

        # Existing media only gets the watches it is missing
        if not existing and not helpers.should_process_media(
            self.existing_media,
            self.to_delete,
            media_type,
            Sources.TMDB.value,
            media_id,
            self.mode,
        ):
            return

        if media_type == MediaTypes.MOVIE.value:
            self._process_movie(media_id, media, existing)
        else:
            self._process_series(media_id, media, existing)

    def _is_existing_watch(self, watch_key, date):
        """Return whether the user already has a watch on the same day."""
        return any(
            _is_same_day(existing_date, date)
            for existing_date in self.existing_watches.get(watch_key, ())
        )

    def _process_movie(self, media_id, media, existing):
        """Add the watch of a movie, unless it already exists."""
        date = _parse_date(media["date"])
        watch_key = helpers.get_watch_key(
            MediaTypes.MOVIE.value, Sources.TMDB.value, media_id
        )
        if existing and self._is_existing_watch(watch_key, date):
            return

        # Complete the unwatched movie instead of adding another one
        if (
            existing
            and existing.end_date is None
            and helpers.advance_status(existing, Status.COMPLETED.value)
        ):
            existing.start_date = existing.start_date or date
            existing.end_date = date
            existing.progress = 1
            existing.progressed_at = timezone.now()
            self.to_update[MediaTypes.MOVIE.value][existing.pk] = existing
            return

        self._create_db_entry(
            title=media["title"],
            media_id=media_id,
            media_type=media["media_type"],
            image=media["image"],
            date=date,
        )

    def _process_series(self, media_id, media, existing):
        """Add the episode watches of a show that don't exist yet."""
        # Shows are created before their seasons and episodes, which reference them
        series = existing or self._create_db_entry(
            title=media["title"],
            media_id=media_id,
            media_type=media["media_type"],
            image=media["image"],
            status=Status.IN_PROGRESS.value,
        )
        if not series:
            return

        season_statuses = {
            season_number: season.status
            for (source, tv_id, season_number), season in self.existing_seasons.items()
            if source == Sources.TMDB.value and tv_id == media_id
        }
        first_watches = [
            first_watch
            for season in media["seasons"]
            for first_watch in self._process_season(
                media_id, media["title"], season, season_statuses
            )
        ]
        if not first_watches:
            return

        status = _series_completion_status(
            media["number_of_seasons"], season_statuses.values()
        )
        if existing:
            self._sync_status(
                MediaTypes.TV.value, existing, status, first_watch=any(first_watches)
            )
        else:
            series.status = status

    def _process_season(self, media_id, title, season, season_statuses):
        """Add the missing episode watches of a season and update its status.

        Returns whether each added watch is the first one of its episode.
        """
        season_number = season["season_number"]
        season_key = (Sources.TMDB.value, media_id, season_number)
        first_watches = []
        missing_watches = []

        for episode in season["watched_episodes"]:
            date = _parse_date(episode["date"])
            watch_key = helpers.get_watch_key(
                MediaTypes.EPISODE.value, *season_key, episode["episode_number"]
            )
            if not self._is_existing_watch(watch_key, date):
                first_watches.append(watch_key not in self.existing_watches)
                missing_watches.append((episode, date))

        if not missing_watches:
            return first_watches

        watched_episodes = [
            *(episode["episode_number"] for episode in season["watched_episodes"]),
            *(
                episode_number
                for _type, *key, episode_number in self.existing_watches
                if tuple(key) == season_key
            ),
        ]
        status = _season_completion_status(
            watched_episodes, season["number_of_episodes"]
        )

        existing = self.existing_seasons.get(season_key)
        if existing:
            self._sync_status(
                MediaTypes.SEASON.value,
                existing,
                status,
                first_watch=any(first_watches),
            )
            status = existing.status
        else:
            self._create_db_entry(
                title=title,
                media_id=media_id,
                media_type=MediaTypes.SEASON,
                image=season["image"],
                status=status,
                season_number=season_number,
            )
        season_statuses[season_number] = status

        for episode, date in missing_watches:
            self._create_db_entry(
                title=title,
                media_id=media_id,
                media_type=MediaTypes.EPISODE,
                image=episode["image"],
                season_number=season_number,
                episode_number=episode["episode_number"],
                date=date,
            )

        return first_watches

    def _sync_status(self, media_type, media, status, *, first_watch):
        """Move the status of an existing show or season to match its watches."""
        changed = helpers.advance_status(media, status)

        # An episode watched for the first time reopens its completed show
        if first_watch and status != Status.COMPLETED.value:
            changed = helpers.reopen_status(media) or changed

        if changed:
            self.to_update[media_type][media.pk] = media

    def _create_db_entry(  # noqa: PLR0913
        self,
        *,
        title,
        media_id,
        media_type,
        image,
        status=Status.COMPLETED.value,
        date=None,
        season_number=None,
        episode_number=None,
    ):
        item, _created = app.models.Item.objects.update_or_create(
            media_id=str(media_id),
            source=Sources.TMDB.value,
            media_type=media_type,
            season_number=season_number,
            episode_number=episode_number,
            defaults={
                "title": title,
                "image": image,
            },
        )

        model = apps.get_model(app_label="app", model_name=media_type)
        instance = model(item=item)

        row = {
            "source": Sources.TMDB.value,
            "media_id": media_id,
            "media_type": media_type,
        }

        if media_type is not MediaTypes.EPISODE:
            instance.user = self.user
            row["status"] = status
        else:
            row["end_date"] = date

        if media_type is MediaTypes.MOVIE:
            row["end_date"] = date
            row["start_date"] = date
            # The movie form has no progress field
            instance.progress = 1

        form = app.forms.get_form_class(media_type)(
            row,
            instance=instance,
        )

        if form.is_valid():
            form.instance._history_date = date or timezone.now()
            self.bulk_media[media_type].append(form.instance)
            return form.instance

        error_msg = f"{media_id} ({media_type}): {form.errors.as_json()}"
        self.warnings.append(error_msg)
        logger.error(error_msg)
        return None
