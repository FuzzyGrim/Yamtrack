import logging
import re
from collections import defaultdict
from datetime import UTC, datetime
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

import app
from app.models import MediaTypes, Sources, Status
from app.providers import services
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError

logger = logging.getLogger(__name__)

PAGE_SIZE = 500

# A game that can't be read is skipped, but this many in a row means the server
# went away.
MAX_CONSECUTIVE_FAILURES = 3

STATUS_MAPPING = {
    "playing": Status.IN_PROGRESS.value,
    "paused": Status.PAUSED.value,
    "beaten": Status.COMPLETED.value,
    "completed": Status.COMPLETED.value,
    "dropped": Status.DROPPED.value,
    "backlog": Status.PLANNING.value,
    "wishlist": Status.PLANNING.value,
}

# Vestigo also keeps dates known only to the year or month, like "2004-06".
FULL_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def importer(url, user, mode, token=None):
    """Import the user's games from a Vestigo server."""
    vestigo_importer = VestigoImporter(url, user, mode, token)
    return vestigo_importer.import_data()


def clean_url(url):
    """Return the address of a Vestigo server, without a path, or raise an error."""
    msg = _("Enter the Vestigo server address, like http://192.168.1.10:7720")

    try:
        parts = urlsplit(url.strip())
        valid = parts.scheme in ("http", "https") and parts.hostname
        # Reading the port raises an error when it isn't a number
        valid = valid and parts.port != 0 and "@" not in parts.netloc
    except ValueError as error:
        raise MediaImportError(msg) from error

    if not valid:
        raise MediaImportError(msg)

    return f"{parts.scheme}://{parts.netloc}"


class VestigoImporter:
    """Class to handle importing user game data from Vestigo."""

    def __init__(self, url, user, mode, token=None):
        """Initialize the importer with server details, user and mode.

        Args:
            url (str): Address of the Vestigo server
            user: Django user object to import data for
            mode (str): Import mode ("new" or "overwrite")
            token (str): Encrypted Vestigo API token, if the server needs one
        """
        self.url = clean_url(url)
        self.user = user
        self.mode = mode
        self.token = helpers.decrypt(token) if token else None
        self.warnings = []

        self.existing_media = helpers.get_existing_media(user)

        self.to_delete = defaultdict(lambda: defaultdict(set))

        self.bulk_media = defaultdict(list)
        self.bulk_media_updates = defaultdict(list)

        logger.info(
            "Initialized Vestigo importer for user %s with mode %s",
            user.username,
            mode,
        )

    def import_data(self):
        """Import the user's Vestigo games."""
        self._check_server()

        for media_id, games in self._match_games(self._get_games()).items():
            # Vestigo can keep apart two copies that are the same game in IGDB
            games.sort(key=lambda game: game["progress"], reverse=True)
            game, *others = games
            for other in others:
                self.warnings.append(
                    _("%(title)s: Same game in %(source)s as %(other)s, not imported")
                    % {
                        "title": other["title"],
                        "source": Sources.IGDB.label,
                        "other": game["title"],
                    }
                )
            self._process_game(media_id, game)

        helpers.cleanup_existing_media(self.to_delete, self.user)
        helpers.bulk_create_media(self.bulk_media, self.user)
        helpers.bulk_update_media(
            self.bulk_media_updates,
            helpers.EXISTING_MEDIA_UPDATE_FIELDS,
            self.user,
        )

        imported_games = len(self.bulk_media[MediaTypes.GAME.value]) + len(
            self.bulk_media_updates[MediaTypes.GAME.value]
        )
        imported_counts = (
            {MediaTypes.GAME.value: imported_games} if imported_games else {}
        )

        logger.info(
            "Vestigo import completed for user %s: %s",
            self.user.username,
            imported_counts,
        )

        return imported_counts, "\n".join(dict.fromkeys(self.warnings))

    def _request(self, path, params=None):
        """Get a path of the Vestigo API."""
        not_vestigo = _("%(url)s did not answer as a Vestigo server") % {
            "url": self.url
        }

        try:
            # A redirect isn't followed, so the token only goes to this address
            response = services.session.get(
                f"{self.url}/api/v1{path}",
                params=params,
                headers={"Authorization": f"Bearer {self.token}"} if self.token else {},
                timeout=settings.REQUEST_TIMEOUT,
                allow_redirects=False,
            )
            response.raise_for_status()
            data = response.json()
        except requests.HTTPError as error:
            if error.response.status_code in (
                requests.codes.unauthorized,
                requests.codes.forbidden,
            ):
                msg = _("Vestigo refused the request. Please check the API token.")
                raise MediaImportError(msg) from error
            raise MediaImportError(not_vestigo) from error
        except requests.RequestException as error:
            raise MediaImportError(not_vestigo) from error

        if not isinstance(data, dict):
            raise MediaImportError(not_vestigo)
        return data

    def _check_server(self):
        """Check that the address is a Vestigo server."""
        if self._request("/health").get("app") != "vestigo":
            msg = _("%(url)s did not answer as a Vestigo server") % {"url": self.url}
            raise MediaImportError(msg)

    def _get_games(self):
        """Return the games of the Vestigo library that have something to track."""
        games = {}
        offset = 0
        total = 1

        while offset < total:
            page = self._request(
                "/games",
                {"limit": PAGE_SIZE, "offset": offset, "sort": "added"},
            )
            total = page.get("total", 0)
            # By ID, as a game added meanwhile moves the others to the next page
            games.update({game["id"]: game for game in page.get("items", [])})
            offset += PAGE_SIZE

        return [game for game in games.values() if self._determine_status(game)]

    def _match_games(self, games):
        """Return the values to import by IGDB ID."""
        matched = defaultdict(list)
        failures = 0

        for game in games:
            title = game["title"]
            try:
                details = self._request(f"/games/{game['id']}")
            except MediaImportError:
                failures += 1
                if failures == MAX_CONSECUTIVE_FAILURES:
                    raise
                self.warnings.append(
                    _("%(title)s: Couldn't be read from Vestigo") % {"title": title}
                )
                continue
            failures = 0

            try:
                media_id = self._match_with_igdb(title, details)
                if not media_id:
                    self.warnings.append(
                        _("%(title)s: Couldn't find a match in %(source)s")
                        % {"title": title, "source": Sources.IGDB.label}
                    )
                    continue
                matched[media_id].append(self._get_values(game, details))
            except (ValueError, KeyError, TypeError) as error:
                msg = _("Error processing entry: %(row)s") % {"row": title}
                raise MediaImportUnexpectedError(msg) from error

        return matched

    def _match_with_igdb(self, title, details):
        """Return the IGDB ID of a game, creating its item if needed."""
        media_id = (details.get("meta") or {}).get("igdb_id")

        if media_id:
            media_id = str(media_id)
            if self._get_item(media_id):
                return media_id
            try:
                metadata = services.get_media_metadata(
                    MediaTypes.GAME.value,
                    media_id,
                    Sources.IGDB.value,
                )
            except services.ProviderAPIError as error:
                if error.status_code != requests.codes.not_found:
                    raise
                # IGDB removes games it had twice, so look for the title
                logger.debug("IGDB ID %s of %s not found", media_id, title)
            else:
                return self._create_item(media_id, metadata)

        results = services.search(
            MediaTypes.GAME.value,
            title,
            1,
            show_adult_titles=self.user.show_adult_titles,
        ).get("results", [])
        if not results:
            return None

        media_id = str(results[0]["media_id"])
        return self._create_item(media_id, results[0])

    def _get_item(self, media_id):
        """Return the item of an IGDB game if Yamtrack has it."""
        return app.models.Item.objects.filter(
            media_id=media_id,
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
        ).first()

    def _create_item(self, media_id, metadata):
        """Create the item of an IGDB game if needed, return its ID."""
        app.models.Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            defaults={"title": metadata["title"], "image": metadata["image"]},
        )
        return media_id

    def _process_game(self, media_id, values):
        """Add a game or update the one already in Yamtrack."""
        title = values.pop("title")
        last_played = values.pop("last_played")

        existing_game = self.existing_media[MediaTypes.GAME.value][
            Sources.IGDB.value
        ].get(media_id)

        # Existing games only get what they are missing
        if existing_game and self.mode == "new":
            self._sync_existing_game(existing_game, values)
            return

        if not helpers.should_process_media(
            self.existing_media,
            self.to_delete,
            MediaTypes.GAME.value,
            Sources.IGDB.value,
            media_id,
            self.mode,
        ):
            return

        game = app.models.Game(item=self._get_item(media_id), user=self.user, **values)
        if last_played:
            game._history_date = last_played
        self.bulk_media[MediaTypes.GAME.value].append(game)
        logger.debug("Added Vestigo game %s", title)

    def _sync_existing_game(self, game, values):
        """Fill in what an existing game is missing, without undoing anything."""
        changed = helpers.sync_existing_media(game, values)

        # Planned games that were played but not recently are paused, like in a
        # fresh import, as paused isn't a status an import moves forward to
        if (
            game.status == Status.PLANNING.value
            and values["status"] == Status.PAUSED.value
        ):
            game.status = values["status"]
            changed = True

        if changed:
            self.bulk_media_updates[MediaTypes.GAME.value].append(game)

    def _get_values(self, game, details):
        """Return the values of a game as Yamtrack stores them."""
        status = self._determine_status(game)
        dates = details.get("dates") or {}
        finished = "completed" if game["status"] == "completed" else "beaten"
        rating = game.get("rating")
        last_played = game.get("last_played_at")

        return {
            "title": game["title"],
            "last_played": (
                datetime.fromtimestamp(last_played / 1000, tz=UTC)
                if last_played
                else None
            ),
            "status": status,
            "score": round(rating, 1) if rating is not None else None,
            "progress": self._get_playtime(details),
            "notes": game.get("notes") or "",
            "start_date": (
                self._parse_date(dates.get("started"))
                if status != Status.PLANNING.value
                else None
            ),
            "end_date": (
                self._parse_date(dates.get(finished))
                if status == Status.COMPLETED.value
                else None
            ),
        }

    def _determine_status(self, game):
        """Return the status of a game, None when there is nothing to track.

        Games without a status in Vestigo follow their playtime, like in the Steam
        import, and are left out when they were never played.
        """
        status = STATUS_MAPPING.get(game["status"])
        if status:
            return status
        if not game.get("played") and not game.get("minutes"):
            return None
        if game.get("recent_minutes"):
            return Status.IN_PROGRESS.value
        return Status.PAUSED.value

    def _get_playtime(self, details):
        """Return the minutes played, without copies the user left out in Vestigo.

        The hours Vestigo assumes for consoles that don't report any are a guess,
        so they are left out too.
        """
        return sum(
            entry.get("playtime_min") or 0
            for entry in details.get("entries", [])
            if not entry.get("excluded") and entry.get("kind") != "assumed"
        )

    def _parse_date(self, date):
        """Return a date set in Vestigo as a datetime object.

        A date that isn't set can have a clue, like the last time the game was
        played. Those are guesses, except for the last achievement of a completed
        game, which Vestigo counts as the day it was completed.
        """
        date = date or {}
        clue = date.get("clue") or {}
        day = date.get("on")
        if not day and clue.get("from") == "achievements":
            day = clue.get("on")

        if not day or not FULL_DATE.fullmatch(day):
            return None

        return datetime.strptime(day, "%Y-%m-%d").replace(
            tzinfo=timezone.get_current_timezone(),
        )
