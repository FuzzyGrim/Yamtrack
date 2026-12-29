"""Importer for TV Time GDPR export archives.

TV Time identifies TV shows and episodes with TheTVDB ids, which map to
Yamtrack's TMDB source through TMDB's ``/find?external_source=tvdb_id``
endpoint (see ``TVTimeImporter._map_series``). Movies are only exported with a
title and release date (no TheTVDB/TMDB/IMDb id), so they are matched to TMDB
by title search instead (see ``TVTimeImporter._search_movie``).
"""

import csv
import io
import logging
import re
import zipfile
from collections import defaultdict

import requests
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

import app
from app.models import MediaTypes, Sources, Status
from app.providers import services, tmdb
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError
from lists.models import CustomList, CustomListItem

logger = logging.getLogger(__name__)

# The custom-list export is a dump of Go maps, e.g.
# ``map[created_at:... id:83322 type:series]``. This matches one such map block
# (list items never contain nested arrays).
_GO_MAP_BLOCK = re.compile(r"map\[([^\[\]]*)\]")

# A key of a Go map, at the start of the map body or after a space.
_GO_MAP_KEY = re.compile(r"(?:^|(?<= ))([a-z_]+):")

# The keys of a list in the custom-list export's ``collection`` row. Only these
# start a field, so a value such as ``Shows to watch: comedies`` stays whole.
LIST_METADATA_KEYS = frozenset(
    {
        "created_at",
        "description",
        "fanart",
        "is_public",
        "name",
        "order",
        "posters",
        "s_key",
        "type",
        "updated_at",
        "user_id",
    },
)

# TV Time delivers a GDPR export as a zip with one CSV per database table. The
# file names are inconsistent (hyphens, underscores, service prefixes), so we
# match them by a normalized key (lowercase, alphanumeric only) instead of an
# exact name.
FILE_WATCHED_V2 = "trackingprodrecordsv2csv"
FILE_WATCHED_V1 = "trackingprodrecordscsv"
FILE_WATCHED_SIMPLE = "watchedonepisodecsv"
FILE_SHOW_DATA = "usertvshowdatacsv"
FILE_FOLLOWED = "followedtvshowcsv"
FILE_LISTS = "listsprodlistscsv"

KNOWN_FILES = {
    FILE_WATCHED_V2,
    FILE_WATCHED_V1,
    FILE_WATCHED_SIMPLE,
    FILE_SHOW_DATA,
    FILE_FOLLOWED,
    FILE_LISTS,
}

# The archive is expanded in the worker, so cap how much the CSV files it reads
# may hold uncompressed.
MAX_EXPORT_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


def _normalize_name(name):
    """Return a lowercase, alphanumeric-only key for a zip member name."""
    basename = name.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(char for char in basename.lower() if char.isalnum())


def _go_top_level_maps(blob):
    """Return the bodies of the outermost ``map[...]`` blocks of a Go dump."""
    bodies = []
    start = blob.find("map[")
    while start != -1:
        body_start = start + len("map[")
        depth = 1
        for index in range(body_start, len(blob)):
            if blob[index] == "[":
                depth += 1
            elif blob[index] == "]":
                depth -= 1
                if depth == 0:
                    bodies.append(blob[body_start:index])
                    break
        else:
            # Unterminated block
            break
        start = blob.find("map[", index + 1)
    return bodies


def _go_map_fields(body, keys):
    """Return the ``key: value`` fields of a Go map body, e.g. ``a:1 b:[x y] c:z``.

    Only the given ``keys`` start a field, when they are outside brackets and sort
    after the current key, as Go prints map keys in sorted order. Any other
    ``word:`` is part of the value, like in a list named ``Top list: 2020``.
    """
    depths = []
    depth = 0
    for char in body:
        depths.append(depth)
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1

    starts = []
    for match in _GO_MAP_KEY.finditer(body):
        key = match.group(1)
        if (
            key in keys
            and depths[match.start()] == 0
            and (not starts or key > starts[-1][0])
        ):
            starts.append((key, match.start(), match.end()))

    fields = {}
    for index, (key, _start, value_start) in enumerate(starts):
        value_end = starts[index + 1][1] if index + 1 < len(starts) else len(body)
        fields[key] = body[value_start:value_end].strip()
    return fields


def _go_value(value):
    """Return a Go map value as text, with ``<nil>`` as an empty string."""
    if not value or value == "<nil>":
        return ""
    return value


def importer(file, user, mode):
    """Import media from a TV Time GDPR export zip file."""
    return TVTimeImporter(file, user, mode).import_data()


class TVTimeImporter:
    """Class to handle importing user data from a TV Time export zip."""

    def __init__(self, file, user, mode):
        """Initialize the importer with the uploaded zip, user, and mode.

        Args:
            file: Uploaded TV Time export zip file
            user: Django user object to import data for
            mode (str): Import mode ("new" or "overwrite")
        """
        self.file = file
        self.user = user
        self.mode = mode
        self.warnings = []

        # Track existing media for "new" mode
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

        # Runtime state populated while processing
        self.show_meta = {}  # tvdb_series_id -> {name, is_followed}
        self.name_to_series = {}  # tv_show_name -> tvdb_series_id
        self.tmdb_id_cache = {}  # tvdb_series_id -> tmdb_id (or None)
        self.tv_instances = {}  # tmdb_id -> TV instance
        self.season_instances = {}  # (tmdb_id, tmdb_season) -> Season instance
        self.created_episodes = set()  # (tmdb_id, tmdb_season, tmdb_episode)
        self.movie_tmdb_ids = set()  # tmdb ids already added as movies
        self.movie_item_by_uuid = {}  # TV Time movie uuid -> matched TMDB Item
        self.has_comments = False

        logger.info(
            "Initialized TV Time importer for user %s with mode %s",
            user.username,
            mode,
        )

    def import_data(self):
        """Import all user data from the TV Time export."""
        files = self._read_zip()

        if not any(key in files for key in KNOWN_FILES):
            msg = _(
                "No supported TV Time data found in the zip. Upload the full "
                "GDPR export archive from TV Time."
            )
            raise MediaImportError(msg)

        self._load_show_data(files)

        watched = self._collect_watched(files)
        self._process_watched(watched)
        self._process_watchlist()
        self._process_movies(files)

        helpers.cleanup_existing_media(self.to_delete, self.user)
        helpers.bulk_create_media(self.bulk_media, self.user)
        helpers.bulk_update_media(
            self.to_update,
            helpers.EXISTING_MEDIA_UPDATE_FIELDS,
            self.user,
        )

        # Lists reference Items directly, so build them after media is created.
        self._process_lists(files)

        if self.has_comments:
            self.warnings.append(
                _(
                    "Comments were not imported: TV Time exports them without an "
                    "identifier that can be matched to %(source)s."
                )
                % {"source": Sources.TMDB.label},
            )

        imported_counts = {
            media_type: len(media_list)
            for media_type, media_list in self.bulk_media.items()
        }

        deduplicated_messages = "\n".join(dict.fromkeys(self.warnings))
        return imported_counts, deduplicated_messages

    def _read_zip(self):
        """Read the uploaded zip and return the recognized CSV files as rows.

        Only the media files in ``KNOWN_FILES`` are read; every other member is
        ignored. A TV Time export also contains account files such as
        ``access_token.csv`` and ``auth-prod-login.csv`` (password hashes,
        tokens) which are never opened.
        """
        try:
            archive = zipfile.ZipFile(self.file)
        except zipfile.BadZipFile as error:
            msg = _("Invalid file. Please upload the TV Time export zip file.")
            raise MediaImportError(msg) from error

        files = {}
        with archive:
            members = []
            uncompressed_size = 0
            for info in archive.infolist():
                if info.is_dir() or not info.filename.lower().endswith(".csv"):
                    continue

                normalized = _normalize_name(info.filename)

                if "comments" in normalized:
                    self.has_comments = True

                if normalized not in KNOWN_FILES:
                    continue

                # file_size is what the archive declares, so this is a guard
                # against oversized exports rather than crafted archives
                uncompressed_size += info.file_size
                if uncompressed_size > MAX_EXPORT_UNCOMPRESSED_BYTES:
                    msg = _(
                        "The uncompressed TV Time export archive is too large to "
                        "import."
                    )
                    raise MediaImportError(msg)

                members.append((normalized, info))

            for normalized, info in members:
                files[normalized] = list(
                    csv.DictReader(io.StringIO(self._read_member(archive, info))),
                )

        return files

    def _read_member(self, archive, info):
        """Read a single zip member as text."""
        # Bit 0 of the flags marks an encrypted member
        if info.flag_bits & 0x1:
            msg = _(
                "This TV Time export is password-protected. Extract it and upload "
                "its files as a zip without a password."
            )
            raise MediaImportError(msg)

        try:
            raw = archive.read(info)
        except NotImplementedError as error:
            msg = _(
                "This archive uses an unsupported compression method. Extract it "
                "and upload its files as a new zip."
            )
            raise MediaImportError(msg) from error

        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            msg = _("Could not read %(file)s from the TV Time export.") % {
                "file": info.filename,
            }
            raise MediaImportError(msg) from error

    def _load_show_data(self, files):
        """Load per-show metadata (follow status and TVDB series ids)."""
        for row in files.get(FILE_SHOW_DATA, []):
            series_id = (row.get("tv_show_id") or "").strip()
            name = (row.get("tv_show_name") or "").strip()
            if not series_id:
                continue

            self.show_meta[series_id] = {
                "name": name,
                "is_followed": row.get("is_followed") == "1",
            }
            if name:
                self.name_to_series[name] = series_id

        # followed_tv_show.csv adds shows the user follows but may not have
        # any tracked episodes for.
        for row in files.get(FILE_FOLLOWED, []):
            series_id = (row.get("tv_show_id") or "").strip()
            name = (row.get("tv_show_name") or "").strip()
            if not series_id:
                continue

            entry = self.show_meta.setdefault(
                series_id,
                {"name": name, "is_followed": False},
            )
            if row.get("active") == "1":
                entry["is_followed"] = True
            if name and name not in self.name_to_series:
                self.name_to_series[name] = series_id

    def _collect_watched(self, files):
        """Return deduplicated watched episodes grouped by TVDB series id.

        Prefers the comprehensive ``tracking-prod-records-v2`` file and falls
        back to ``watched_on_episode`` when it is not present.
        """
        watched = defaultdict(dict)  # series_id -> {episode_id: entry}

        if FILE_WATCHED_V2 in files:
            rows = files[FILE_WATCHED_V2]
            for row in rows:
                self._add_watched_entry(
                    watched,
                    series_id=(row.get("s_id") or "").strip(),
                    series_name=(row.get("series_name") or "").strip(),
                    season=row.get("season_number"),
                    episode=row.get("episode_number"),
                    episode_id=(row.get("episode_id") or "").strip(),
                    watched_at=row.get("created_at"),
                )
        else:
            rows = files.get(FILE_WATCHED_SIMPLE, [])
            for row in rows:
                name = (row.get("tv_show_name") or "").strip()
                self._add_watched_entry(
                    watched,
                    series_id=self.name_to_series.get(name, ""),
                    series_name=name,
                    season=row.get("episode_season_number"),
                    episode=row.get("episode_number"),
                    episode_id=(row.get("episode_id") or "").strip(),
                    watched_at=row.get("created_at"),
                )

        return watched

    def _add_watched_entry(
        self,
        watched,
        *,
        series_id,
        series_name,
        season,
        episode,
        episode_id,
        watched_at,
    ):
        """Add a single watched episode, keeping the earliest watch date."""
        if not series_id:
            if series_name:
                self.warnings.append(
                    _("%(title)s: could not determine its TV Time series id.")
                    % {"title": series_name},
                )
            return

        try:
            season_number = int(season)
            episode_number = int(episode)
        except (TypeError, ValueError):
            return

        if series_id not in self.show_meta:
            self.show_meta[series_id] = {
                "name": series_name,
                "is_followed": False,
            }

        key = episode_id or f"{season_number}:{episode_number}"
        watched_at = self._parse_dt(watched_at)

        existing = watched[series_id].get(key)
        if existing and existing["watched_at"] and watched_at:
            watched_at = min(existing["watched_at"], watched_at)

        watched[series_id][key] = {
            "season": season_number,
            "episode": episode_number,
            "episode_id": episode_id,
            "watched_at": watched_at,
        }

    def _parse_dt(self, value):
        """Parse a TV Time timestamp into an aware datetime."""
        if not value:
            return None

        parsed = parse_datetime(value.strip())
        if parsed and timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
        return parsed

    def _get_existing(self, media_type, tmdb_id, season_number=None):
        """Get the media already in Yamtrack, only tracked in "new" mode."""
        if self.mode != "new":
            return None

        if media_type == MediaTypes.SEASON.value:
            return self.existing_seasons.get(
                (Sources.TMDB.value, tmdb_id, season_number),
            )

        return self.existing_media[media_type][Sources.TMDB.value].get(tmdb_id)

    def _has_watch(self, tmdb_id, season_number, episode_number):
        """Return whether the user already has a watch of an episode.

        TV Time exports a single watch per episode, so any watch the user has,
        whatever its date, is the same one and isn't added again.
        """
        watch_key = helpers.get_watch_key(
            MediaTypes.EPISODE.value,
            Sources.TMDB.value,
            tmdb_id,
            season_number,
            episode_number,
        )
        return bool(self.existing_watches.get(watch_key))

    def _set_status(self, media_type, media, status):
        """Set the status, only moving existing media forward."""
        if media.pk is None:
            media.status = status
        elif helpers.advance_status(media, status):
            self.to_update[media_type][media.pk] = media

    def _reopen_status(self, media_type, media):
        """Move completed existing media back to in progress."""
        if helpers.reopen_status(media):
            self.to_update[media_type][media.pk] = media

    def _process_watched(self, watched):
        """Create TV, season and episode records for watched episodes."""
        for series_id, episodes in watched.items():
            series_name = self.show_meta.get(series_id, {}).get("name", series_id)
            try:
                self._process_series(series_id, series_name, episodes)
            except (MediaImportError, MediaImportUnexpectedError):
                raise
            except Exception as error:
                msg = _("Error processing TV Time series: %(title)s") % {
                    "title": series_name,
                }
                raise MediaImportUnexpectedError(msg) from error

    def _process_series(self, series_id, series_name, episodes):
        """Process all watched episodes for a single TV series."""
        tmdb_id = self._map_series(series_id, series_name)
        if not tmdb_id:
            return

        # Existing shows only get the episodes they are missing
        if not self._get_existing(
            MediaTypes.TV.value,
            tmdb_id,
        ) and not helpers.should_process_media(
            self.existing_media,
            self.to_delete,
            MediaTypes.TV.value,
            Sources.TMDB.value,
            tmdb_id,
            self.mode,
        ):
            return

        tv_metadata = self._get_metadata(MediaTypes.TV.value, tmdb_id, series_name)
        if not tv_metadata:
            return

        tv_instance = self._get_or_create_tv(tmdb_id, tv_metadata)

        # Group episodes by season to fetch each season's metadata once.
        by_season = defaultdict(list)
        for entry in episodes.values():
            by_season[entry["season"]].append(entry)

        for season_number, season_episodes in sorted(by_season.items()):
            self._process_season(
                tmdb_id,
                season_number,
                season_episodes,
                tv_instance,
                tv_metadata,
                series_name,
            )

    def _process_season(
        self,
        tmdb_id,
        season_number,
        season_episodes,
        tv_instance,
        tv_metadata,
        series_name,
    ):
        """Process the watched episodes of a single season.

        TV Time uses TheTVDB numbering, which often differs from TMDB
        (especially for long-running anime). Episodes whose number is not valid
        for this TMDB season -- or whose whole season does not exist on TMDB --
        are resolved directly from their TheTVDB episode id instead of skipped.
        """
        season_metadata = self._get_metadata(
            MediaTypes.SEASON.value,
            tmdb_id,
            series_name,
            season_number,
            warn=False,
        )

        if not season_metadata:
            for entry in season_episodes:
                self._resolve_episode_by_tvdb(
                    tmdb_id,
                    tv_instance,
                    tv_metadata,
                    entry,
                    series_name,
                    season_number,
                )
            return

        valid_episode_numbers = {
            ep["episode_number"] for ep in season_metadata["episodes"]
        }

        # Create the season lazily, only once a valid episode is found, so a
        # season made up entirely of mismatched episodes does not leave an
        # empty Season behind.
        season_instance = None
        for entry in season_episodes:
            episode_number = entry["episode"]

            if episode_number not in valid_episode_numbers:
                self._resolve_episode_by_tvdb(
                    tmdb_id,
                    tv_instance,
                    tv_metadata,
                    entry,
                    series_name,
                    season_number,
                )
                continue

            if season_instance is None:
                season_instance = self._get_or_create_season(
                    tmdb_id,
                    season_number,
                    season_metadata,
                    tv_instance,
                )

            self._add_episode(
                tmdb_id,
                season_number,
                episode_number,
                watched_at=entry["watched_at"],
                season_metadata=season_metadata,
                tv_metadata=tv_metadata,
                season_instance=season_instance,
            )

    def _add_episode(
        self,
        tmdb_id,
        season_number,
        episode_number,
        *,
        watched_at,
        season_metadata,
        tv_metadata,
        season_instance,
    ):
        """Create an episode (deduplicated) and update completion status."""
        tv_instance = self.tv_instances[tmdb_id]
        episode_key = (tmdb_id, season_number, episode_number)
        if episode_key in self.created_episodes:
            return
        self.created_episodes.add(episode_key)

        if self._has_watch(tmdb_id, season_number, episode_number):
            return

        # An episode watched for the first time reopens its completed show
        for media_type, media in (
            (MediaTypes.TV.value, tv_instance),
            (MediaTypes.SEASON.value, season_instance),
        ):
            if media.pk is not None:
                self._reopen_status(media_type, media)
                self._set_status(media_type, media, Status.IN_PROGRESS.value)

        self._create_episode(
            tmdb_id,
            season_number,
            episode_number,
            watched_at=watched_at,
            season_metadata=season_metadata,
            tv_metadata=tv_metadata,
            season_instance=season_instance,
        )

        self._update_completion_status(
            season_instance,
            tv_instance,
            season_number,
            episode_number,
            season_metadata,
            tv_metadata,
        )

    def _resolve_episode_by_tvdb(
        self,
        tmdb_id,
        tv_instance,
        tv_metadata,
        entry,
        series_name,
        tv_time_season,
    ):
        """Place an episode using its TheTVDB episode id when TMDB numbering differs."""
        resolved = self._find_episode(entry.get("episode_id"))

        # Only handle episodes that resolve to the same TMDB show; anything else
        # (or an unresolvable id) is reported so the user can add it manually.
        if not resolved or resolved["tmdb_show_id"] != tmdb_id:
            self._warn_episode_not_found(series_name, tv_time_season, entry)
            return

        season_number = resolved["season"]
        episode_number = resolved["episode"]

        season_metadata = self._get_metadata(
            MediaTypes.SEASON.value,
            tmdb_id,
            series_name,
            season_number,
        )
        if not season_metadata:
            return

        valid_episode_numbers = {
            ep["episode_number"] for ep in season_metadata["episodes"]
        }
        if episode_number not in valid_episode_numbers:
            self._warn_episode_not_found(series_name, tv_time_season, entry)
            return

        season_instance = self._get_or_create_season(
            tmdb_id,
            season_number,
            season_metadata,
            tv_instance,
        )
        self._add_episode(
            tmdb_id,
            season_number,
            episode_number,
            watched_at=entry["watched_at"],
            season_metadata=season_metadata,
            tv_metadata=tv_metadata,
            season_instance=season_instance,
        )

    def _warn_episode_not_found(self, series_name, season_number, entry):
        """Warn that an episode of the export isn't on TMDB."""
        self.warnings.append(
            _("%(item_identifier)s: not found in %(source)s.")
            % {
                "item_identifier": f"{series_name} S{season_number}E{entry['episode']}",
                "source": Sources.TMDB.label,
            },
        )

    def _warn_not_matched(self, title):
        """Warn that a show or movie of the export couldn't be matched to TMDB."""
        self.warnings.append(
            _("%(title)s: could not be matched in %(source)s.")
            % {"title": title, "source": Sources.TMDB.label},
        )

    def _find_episode(self, episode_tvdb_id):
        """Resolve a TheTVDB episode id to a TMDB show/season/episode."""
        if not episode_tvdb_id:
            return None

        try:
            response = tmdb.find(episode_tvdb_id, "tvdb_id")
        except services.ProviderAPIError as error:
            logger.warning(
                "Error resolving TVDB episode id %s: %s",
                episode_tvdb_id,
                error,
            )
            return None

        results = response.get("tv_episode_results") or []
        if not results:
            return None

        episode = results[0]
        return {
            "tmdb_show_id": str(episode["show_id"]),
            "season": episode["season_number"],
            "episode": episode["episode_number"],
        }

    def _map_series(self, series_id, series_name):
        """Map a TVDB series id to a TMDB id, caching the lookup."""
        if series_id in self.tmdb_id_cache:
            return self.tmdb_id_cache[series_id]

        tmdb_id = None
        try:
            response = tmdb.find(series_id, "tvdb_id")
        except services.ProviderAPIError as error:
            logger.warning("Error looking up TVDB id %s: %s", series_id, error)
            response = {}

        # Prefer the TheTVDB->TMDB link; fall back to a title search when TMDB
        # has no such link (common for reboots, regional cuts and new shows).
        results = response.get("tv_results") or []
        tmdb_id = str(results[0]["id"]) if results else self._search_tv(series_name)

        if not tmdb_id:
            self._warn_not_matched(series_name)

        self.tmdb_id_cache[series_id] = tmdb_id
        return tmdb_id

    def _search_tv(self, series_name):
        """Fall back to matching a show to TMDB by title."""
        if not series_name:
            return None

        try:
            results = services.search(MediaTypes.TV.value, series_name, 1)["results"]
        except services.ProviderAPIError as error:
            logger.warning("Error searching TMDB for show %s: %s", series_name, error)
            return None

        if not results:
            return None

        wanted = series_name.casefold()
        best = next(
            (r for r in results if r["title"].casefold() == wanted),
            results[0],
        )
        return str(best["media_id"])

    def _get_metadata(
        self,
        media_type,
        tmdb_id,
        title,
        season_number=None,
        *,
        warn=True,
    ):
        """Get metadata for a media item, warning if it is missing."""
        try:
            season_numbers = [season_number] if season_number is not None else None
            return services.get_media_metadata(
                media_type,
                tmdb_id,
                Sources.TMDB.value,
                season_numbers,
            )
        except services.ProviderAPIError as error:
            if error.status_code == requests.codes.not_found:
                if warn:
                    if media_type == MediaTypes.SEASON.value:
                        title = f"{title} S{season_number}"
                    self.warnings.append(
                        _("%(title)s: not found in %(source)s with ID %(tmdb_id)s.")
                        % {
                            "title": title,
                            "source": Sources.TMDB.label,
                            "tmdb_id": tmdb_id,
                        },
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
        """Get or create an Item in the database."""
        item_kwargs = {
            "media_id": tmdb_id,
            "source": Sources.TMDB.value,
            "media_type": media_type,
        }
        if season_number is not None:
            item_kwargs["season_number"] = season_number
        if episode_number is not None:
            item_kwargs["episode_number"] = episode_number

        item, _ = app.models.Item.objects.get_or_create(
            **item_kwargs,
            defaults={
                "title": metadata["title"],
                "image": metadata["image"],
            },
        )
        return item

    def _get_or_create_tv(self, tmdb_id, tv_metadata):
        """Get or create the TV instance for a TMDB show.

        Keyed by the resolved TMDB id (not the TheTVDB id) so that several
        TheTVDB entries resolving to the same show reuse one TV instance.
        """
        if tmdb_id in self.tv_instances:
            return self.tv_instances[tmdb_id]

        existing_tv = self._get_existing(MediaTypes.TV.value, tmdb_id)
        if existing_tv:
            self.tv_instances[tmdb_id] = existing_tv
            return existing_tv

        item = self._get_or_create_item(MediaTypes.TV.value, tmdb_id, tv_metadata)
        tv_instance = app.models.TV(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        tv_instance._history_date = timezone.now()
        self.bulk_media[MediaTypes.TV.value].append(tv_instance)
        self.tv_instances[tmdb_id] = tv_instance
        return tv_instance

    def _get_or_create_season(
        self,
        tmdb_id,
        season_number,
        season_metadata,
        tv_instance,
    ):
        """Get or create the Season instance for a TMDB show season."""
        key = (tmdb_id, season_number)
        if key in self.season_instances:
            return self.season_instances[key]

        existing_season = self._get_existing(
            MediaTypes.SEASON.value,
            tmdb_id,
            season_number,
        )
        if existing_season:
            self.season_instances[key] = existing_season
            return existing_season

        item = self._get_or_create_item(
            MediaTypes.SEASON.value,
            tmdb_id,
            season_metadata,
            season_number,
        )
        season_instance = app.models.Season(
            item=item,
            user=self.user,
            related_tv=tv_instance,
            status=Status.IN_PROGRESS.value,
        )
        season_instance._history_date = timezone.now()
        self.bulk_media[MediaTypes.SEASON.value].append(season_instance)
        self.season_instances[key] = season_instance
        return season_instance

    def _create_episode(
        self,
        tmdb_id,
        season_number,
        episode_number,
        *,
        watched_at,
        season_metadata,
        tv_metadata,
        season_instance,
    ):
        """Create an Episode instance."""
        episode_image = self._get_episode_image(episode_number, season_metadata)
        item = self._get_or_create_item(
            MediaTypes.EPISODE.value,
            tmdb_id,
            {"title": tv_metadata["title"], "image": episode_image},
            season_number,
            episode_number,
        )

        episode_instance = app.models.Episode(
            item=item,
            related_season=season_instance,
            end_date=watched_at,
        )
        episode_instance._history_date = watched_at or timezone.now()
        self.bulk_media[MediaTypes.EPISODE.value].append(episode_instance)

    def _get_episode_image(self, episode_number, season_metadata):
        """Extract the episode image URL from season metadata."""
        for episode in season_metadata["episodes"]:
            if episode["episode_number"] == episode_number and episode.get(
                "still_path",
            ):
                return f"https://image.tmdb.org/t/p/w500{episode['still_path']}"
        return settings.IMG_NONE

    def _update_completion_status(
        self,
        season_instance,
        tv_instance,
        season_number,
        episode_number,
        season_metadata,
        tv_metadata,
    ):
        """Mark the season and show completed when the finale is watched."""
        if episode_number == season_metadata["max_progress"]:
            self._set_status(
                MediaTypes.SEASON.value,
                season_instance,
                Status.COMPLETED.value,
            )

            last_season = tv_metadata.get("last_episode_season")
            if last_season and last_season == season_number:
                self._set_status(
                    MediaTypes.TV.value,
                    tv_instance,
                    Status.COMPLETED.value,
                )

    def _process_watchlist(self):
        """Create planning entries for followed shows without watched episodes."""
        for series_id, meta in self.show_meta.items():
            if not meta.get("is_followed"):
                continue

            tmdb_id = self._map_series(series_id, meta.get("name", series_id))
            if not tmdb_id or tmdb_id in self.tv_instances:
                continue

            # A show the user already tracks has nothing to add from the watchlist
            if self._get_existing(MediaTypes.TV.value, tmdb_id):
                continue

            if not helpers.should_process_media(
                self.existing_media,
                self.to_delete,
                MediaTypes.TV.value,
                Sources.TMDB.value,
                tmdb_id,
                self.mode,
            ):
                continue

            metadata = self._get_metadata(
                MediaTypes.TV.value,
                tmdb_id,
                meta.get("name", series_id),
            )
            if not metadata:
                continue

            item = self._get_or_create_item(MediaTypes.TV.value, tmdb_id, metadata)
            tv_instance = app.models.TV(
                item=item,
                user=self.user,
                status=Status.PLANNING.value,
            )
            tv_instance._history_date = timezone.now()
            self.bulk_media[MediaTypes.TV.value].append(tv_instance)
            self.tv_instances[tmdb_id] = tv_instance

    def _process_movies(self, files):
        """Import movies from the v1 tracking file.

        TV Time only exports movies with an internal UUID and a title, so they
        are matched to The Movie Database by title (and release year), unlike
        TV shows which carry a TheTVDB id.
        """
        rows = files.get(FILE_WATCHED_V1)
        if not rows:
            return

        watched, planned = self._collect_movies(rows)

        for (title, _year), info in watched.items():
            self._import_movie(
                title,
                Status.COMPLETED.value,
                info["watched_at"],
                info["uuids"],
            )

        for key, info in planned.items():
            if key in watched:
                continue
            self._import_movie(key[0], Status.PLANNING.value, None, info["uuids"])

    def _collect_movies(self, rows):
        """Split v1 rows into deduplicated watched and watchlisted movies.

        Each movie carries its TV Time uuid(s) so the same movie can later be
        matched to its resolved TMDB item when it appears in a custom list.
        """
        watched = {}  # (title, year) -> {watched_at, uuids}
        planned = {}  # (title, year) -> {uuids}

        for row in rows:
            if (row.get("entity_type") or "").strip() != "movie":
                continue

            title = (row.get("movie_name") or "").strip()
            if not title:
                continue

            key = (title, self._release_year(row.get("release_date")))
            uuid = (row.get("uuid") or "").strip()
            row_type = (row.get("type") or "").strip()

            if row_type == "watch":
                self._record_watched_movie(watched, key, row, uuid)
            elif row_type in ("towatch", "follow"):
                entry = planned.setdefault(key, {"uuids": set()})
                if uuid:
                    entry["uuids"].add(uuid)

        return watched, planned

    def _record_watched_movie(self, watched, key, row, uuid):
        """Store a watched movie, keeping the earliest watch date."""
        watched_at = self._parse_dt(row.get("watch_date") or row.get("created_at"))
        entry = watched.setdefault(key, {"watched_at": watched_at, "uuids": set()})
        if uuid:
            entry["uuids"].add(uuid)
        current = entry["watched_at"]
        if watched_at and (current is None or watched_at < current):
            entry["watched_at"] = watched_at

    def _release_year(self, release_date):
        """Extract the release year from a TV Time release_date value."""
        if not release_date:
            return None

        digits = release_date.strip()[:4]
        return digits if digits.isdigit() else None

    def _import_movie(self, title, status, watched_at, uuids=()):
        """Match a movie to TMDB by title and create a Movie instance."""
        match = self._search_movie(title)
        if not match:
            self._warn_not_matched(title)
            return

        tmdb_id, matched_title, image = match

        # Create the item and remember the uuid->item mapping unconditionally,
        # so a movie in a custom list can be resolved even when its Movie entry
        # is skipped here (duplicate, or already in the user's library).
        item = self._get_or_create_item(
            MediaTypes.MOVIE.value,
            tmdb_id,
            {"title": matched_title, "image": image},
        )
        for uuid in uuids:
            self.movie_item_by_uuid[uuid] = item

        if tmdb_id in self.movie_tmdb_ids:
            return
        self.movie_tmdb_ids.add(tmdb_id)

        existing_movie = self._get_existing(MediaTypes.MOVIE.value, tmdb_id)
        if existing_movie:
            self._update_existing_movie(existing_movie, status, watched_at)
            return

        if not helpers.should_process_media(
            self.existing_media,
            self.to_delete,
            MediaTypes.MOVIE.value,
            Sources.TMDB.value,
            tmdb_id,
            self.mode,
        ):
            return

        movie_instance = app.models.Movie(
            item=item,
            user=self.user,
            status=status,
            progress=1 if status == Status.COMPLETED.value else 0,
            start_date=watched_at,
            end_date=watched_at,
        )
        movie_instance._history_date = watched_at or timezone.now()
        self.bulk_media[MediaTypes.MOVIE.value].append(movie_instance)

    def _update_existing_movie(self, movie, status, watched_at):
        """Add a watch to a movie the user already has, in "new" mode.

        A planned or in progress movie is completed with the watch date. Watched
        movies are left as they are, as TV Time exports a single watch.
        """
        if status != Status.COMPLETED.value:
            return

        if movie.end_date is None and helpers.advance_status(
            movie,
            Status.COMPLETED.value,
        ):
            movie.end_date = watched_at
            movie.progress = 1
            movie.progressed_at = timezone.now()
            self.to_update[MediaTypes.MOVIE.value][movie.pk] = movie

    def _search_movie(self, title):
        """Return (tmdb_id, title, image) for the best TMDB match, or None.

        Movie titles are exported in their original language. Stylized titles
        (common for Japanese films, e.g. wave-dash decorations and irregular
        spacing) often don't match TMDB's stored title verbatim, so if the exact
        title returns nothing, retry with the decorations/spacing normalized.
        """
        seen = set()
        for query in self._movie_search_queries(title):
            if query in seen:
                continue
            seen.add(query)

            match = self._tmdb_movie_search(query, title)
            if match:
                return match
        return None

    def _movie_search_queries(self, title):
        """Yield progressively normalized search queries for a movie title."""
        # Drop decorative wave dashes (U+3030, U+FF5E, ~) and collapse whitespace.
        stripped = re.sub(r"[\u3030\uff5e~]", " ", title)
        stripped = re.sub(r"\s+", " ", stripped).strip()
        # Japanese titles are frequently written without spaces.
        return [q for q in (title, stripped, stripped.replace(" ", "")) if q]

    def _tmdb_movie_search(self, query, title):
        """Run one TMDB movie search, preferring an exact title match."""
        try:
            results = services.search(MediaTypes.MOVIE.value, query, 1)["results"]
        except services.ProviderAPIError as error:
            logger.warning("Error searching TMDB for movie %s: %s", query, error)
            return None

        if not results:
            return None

        # Prefer an exact (case-insensitive) title match over TMDB's ordering.
        wanted = title.casefold()
        best = next(
            (r for r in results if r["title"].casefold() == wanted),
            results[0],
        )
        return str(best["media_id"]), best["title"], best["image"]

    def _process_lists(self, files):
        """Import TV Time custom lists as Yamtrack custom lists."""
        rows = files.get(FILE_LISTS)
        if not rows:
            return

        metadata = {}
        list_rows = []
        for row in rows:
            if (row.get("s_key") or "").strip() == "collection":
                metadata = self._parse_list_metadata(row.get("lists"))
            elif (row.get("type") or "").strip() == "list":
                list_rows.append(row)

        for row in list_rows:
            try:
                self._create_list(row, metadata)
            except Exception as error:
                s_key = (row.get("s_key") or "").strip()
                msg = _("Error processing TV Time list: %(list)s") % {"list": s_key}
                raise MediaImportUnexpectedError(msg) from error

    def _create_list(self, row, metadata):
        """Create a single custom list and add its resolvable items."""
        s_key = (row.get("s_key") or "").strip()
        meta = metadata.get(s_key, {})
        name = meta.get("name") or (row.get("name") or "").strip() or s_key

        items = self._parse_list_items(row.get("objects"))
        resolved = []
        unmatched_movies = 0
        for entry_type, identifier in items:
            if entry_type == "series":
                item = self._list_series_item(identifier)
            else:
                # Movies only carry a TV Time uuid; resolve it against the
                # movies matched to TMDB from the watch history.
                item = self.movie_item_by_uuid.get(identifier)
                if not item:
                    unmatched_movies += 1
                    continue
            if item:
                resolved.append(item)

        if unmatched_movies:
            self.warnings.append(
                ngettext(
                    "%(list)s: skipped %(count)d list movie that could not be "
                    "matched to %(source)s.",
                    "%(list)s: skipped %(count)d list movies that could not be "
                    "matched to %(source)s.",
                    unmatched_movies,
                )
                % {
                    "list": name,
                    "count": unmatched_movies,
                    "source": Sources.TMDB.label,
                },
            )

        if not resolved:
            return

        custom_list, _created = CustomList.objects.get_or_create(
            owner=self.user,
            name=name,
            defaults={"description": meta.get("description", "")},
        )

        for item in resolved:
            CustomListItem.objects.get_or_create(custom_list=custom_list, item=item)

    def _list_series_item(self, tvdb_id):
        """Resolve a TheTVDB series id from a list to a TMDB TV Item."""
        name = self.show_meta.get(tvdb_id, {}).get("name", tvdb_id)
        tmdb_id = self._map_series(tvdb_id, name)
        if not tmdb_id:
            return None

        metadata = self._get_metadata(MediaTypes.TV.value, tmdb_id, name)
        if not metadata:
            return None

        return self._get_or_create_item(MediaTypes.TV.value, tmdb_id, metadata)

    def _parse_list_metadata(self, blob):
        """Parse the ``collection`` row into ``{s_key: {name, description}}``.

        The value is a Go dump of one map per list, whose values can hold nested
        arrays such as ``fanart:[u]``. Each map is read on its own, so a list
        with a missing field doesn't shift the fields of the others.
        """
        metadata = {}
        for body in _go_top_level_maps(blob or ""):
            fields = _go_map_fields(body, LIST_METADATA_KEYS)
            s_key = fields.get("s_key")
            if not s_key:
                continue

            metadata[s_key] = {
                "name": _go_value(fields.get("name")),
                "description": _go_value(fields.get("description")),
            }
        return metadata

    def _parse_list_items(self, blob):
        """Parse a list's ``objects`` blob into ``(type, identifier)`` tuples.

        Series carry a TheTVDB id; movies carry a TV Time uuid.
        """
        items = []
        for inner in _GO_MAP_BLOCK.findall(blob or ""):
            entry_type = self._go_token(inner, "type")
            if entry_type == "series":
                items.append(("series", self._go_token(inner, "id")))
            elif entry_type == "movie":
                items.append(("movie", self._go_token(inner, "uuid")))
        return items

    def _go_token(self, inner, key):
        """Extract a single-token value for ``key`` from a Go map body."""
        match = re.search(rf"(?:^|\s){key}:(\S+)", inner)
        return match.group(1) if match else None
