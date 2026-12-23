import logging
import time
from collections import defaultdict

import requests
from django.conf import settings
from django.utils.translation import gettext as _

import app
from app.models import MediaTypes, Sources, Status
from app.providers import services
from app.providers.igdb import ExternalGameSource, external_game
from catalog.backfill import work_for_item
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError
from ownership import addons
from ownership.models import Entitlement

logger = logging.getLogger(__name__)

STEAM_API_BASE_URL = "https://api.steampowered.com"


def importer(steam_id, user, mode):
    """Import the user's games from Steam."""
    steam_importer = SteamImporter(steam_id, user, mode)
    return steam_importer.import_data()


class SteamImporter:
    """Class to handle importing user game data from Steam."""

    def __init__(self, steam_id, user, mode):
        """Initialize the importer with user details and mode.

        Args:
            steam_id (str): Steam user ID (64-bit SteamID) to import from
            user: Django user object to import data for
            mode (str): Import mode ("new" or "overwrite")
        """
        self.steam_id = steam_id
        self.user = user
        self.mode = mode
        self.warnings = []
        self.api_key = settings.STEAM_API_KEY

        if not self.api_key:
            msg = _("Steam API key not configured in environment variables")
            raise MediaImportError(msg)

        self.existing_media = helpers.get_existing_media(user)

        self.to_delete = defaultdict(lambda: defaultdict(set))

        self.bulk_media = defaultdict(list)
        self.bulk_media_updates = defaultdict(list)

        logger.info(
            "Initialized Steam importer with mode %s",
            mode,
        )

    def import_data(self):
        """Import user's Steam game library."""
        owned_games = self._get_owned_games()

        if not owned_games:
            logger.info("No games found for the Steam user")
            return {}, ""

        for game_data in owned_games:
            self._process_game(game_data)

        helpers.cleanup_existing_media(self.to_delete, self.user)
        helpers.bulk_create_media(self.bulk_media, self.user)
        helpers.bulk_update_media(
            self.bulk_media_updates,
            {MediaTypes.GAME.value: ["progress", "progressed_at", "status"]},
            self.user,
        )

        addons.link(addons.user_works(self.user), apply=True)

        created_games = len(self.bulk_media[MediaTypes.GAME.value])
        updated_games = len(self.bulk_media_updates[MediaTypes.GAME.value])
        imported_counts = {}
        if created_games or updated_games:
            imported_counts[MediaTypes.GAME.value] = created_games + updated_games

        logger.info(
            "Steam import completed for user %s: %s",
            self.user.username,
            imported_counts,
        )

        return imported_counts, "\n".join(self.warnings) if self.warnings else ""

    def _get_owned_games(self):
        """Fetch owned games from Steam API with retry logic for rate limiting."""
        url = f"{STEAM_API_BASE_URL}/IPlayerService/GetOwnedGames/v0001/"
        params = {
            "key": self.api_key,
            "steamid": self.steam_id,
            "include_appinfo": 1,
            "include_played_free_games": 1,
            "format": "json",
        }

        max_retries = 3
        base_delay = 15

        for attempt in range(max_retries):
            try:
                response = services.api_request("STEAM", "GET", url, params=params)

                if "response" not in response:
                    msg = _("Invalid response from Steam API")
                    raise MediaImportError(msg)

                if "games" not in response["response"]:
                    # User might have private profile or no games
                    logger.warning(
                        "No games found in Steam response",
                    )
                    return []

                games = response["response"]["games"]
                logger.info(
                    "Found %d games for the Steam user",
                    len(games),
                )
                return games  # noqa: TRY300

            except requests.HTTPError as e:
                if e.response.status_code == requests.codes.too_many_requests:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2**attempt)
                        logger.warning(
                            "Steam API rate limited (429). "
                            "Retrying in %d seconds (attempt %d/%d)",
                            delay,
                            attempt + 1,
                            max_retries,
                        )
                        time.sleep(delay)
                        continue
                    msg = _("Steam API rate limit exceeded. Please try again later.")
                    raise MediaImportError(msg) from e
                if e.response.status_code == requests.codes.forbidden:
                    msg = _("Steam profile is private or invalid")
                    raise MediaImportError(msg) from e
                if e.response.status_code == requests.codes.bad_request:
                    msg = _("Bad request to Steam API. Please check the Steam ID.")
                    raise MediaImportError(msg) from e
                if e.response.status_code == requests.codes.unauthorized:
                    msg = _("Invalid Steam API key")
                    raise MediaImportError(msg) from e
                msg = _("Steam API error: %(status_code)s") % {
                    "status_code": e.response.status_code
                }
                raise MediaImportError(msg) from e

        msg = _("Steam API request failed after all retries")
        raise MediaImportUnexpectedError(msg)

    def _process_game(self, game_data):
        """Process a single game from Steam API response."""
        appid = str(game_data["appid"])
        name = game_data.get("name", f"Unknown Game {appid}")
        playtime_forever = game_data.get("playtime_forever", 0)  # in minutes
        playtime_2weeks = game_data.get("playtime_2weeks", 0)  # in minutes

        try:
            # Try to match with IGDB
            igdb_game = self._match_with_igdb(name, appid)

            if not igdb_game:
                # Skip games that can't be matched to IGDB
                logger.debug(
                    "Skipping Steam game %s (appid: %s) - no IGDB match found",
                    name,
                    appid,
                )
                self.warnings.append(
                    _("%(name)s (%(appid)s): Couldn't find a match in %(source)s")
                    % {"name": name, "appid": appid, "source": Sources.IGDB.label}
                )
                return

            media_id = str(igdb_game["media_id"])
            if settings.ML_STEAM_OWNERSHIP:
                self._record_entitlement(igdb_game, appid)
                never_played = playtime_forever == 0
            else:
                never_played = False
            existing_game = self.existing_media[MediaTypes.GAME.value][
                Sources.IGDB.value
            ].get(media_id)

            if existing_game and self.mode == "overwrite":
                self._queue_existing_game_update(
                    existing_game,
                    playtime_forever,
                    playtime_2weeks,
                )
                return

            # Existing games only get the playtime they are missing
            if existing_game and self.mode == "new":
                self._sync_existing_game(
                    existing_game,
                    playtime_forever,
                    playtime_2weeks,
                )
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

            # Use IGDB data if found
            item, _created = app.models.Item.objects.get_or_create(
                media_id=str(igdb_game["media_id"]),
                source=Sources.IGDB.value,
                media_type=MediaTypes.GAME.value,
                defaults={
                    "title": igdb_game["title"],
                    "image": igdb_game["image"],
                },
            )

            # Determine status based on playtime
            if never_played:  # owned, not played: library only, never on the list
                return
            status = self._determine_game_status(playtime_forever, playtime_2weeks)

            # Create game object
            game = app.models.Game(
                item=item,
                user=self.user,
                status=status,
                score=None,
                progress=playtime_forever,
                notes="",  # where it came from lives on the Entitlement
                start_date=None,
                end_date=None,
            )

            self.bulk_media[MediaTypes.GAME.value].append(game)

        except services.ProviderAPIError as e:
            msg = str(e).lower()
            is_not_found = "game with id" in msg and "not found" in msg
            if not is_not_found:
                # still raise all other errors
                raise

            logger.debug(
                "Skipping Steam game %s (appid: %s) - IGDB not found: %s",
                name,
                appid,
                e,
            )
            self.warnings.append(
                _("%(name)s (%(appid)s): Couldn't find a match in %(source)s")
                % {"source": Sources.IGDB.label, "name": name, "appid": appid}
            )

        except (ValueError, KeyError, TypeError) as e:
            logger.warning("Failed to process Steam game %s (%s): %s", name, appid, e)
            self.warnings.append(
                _("Failed to process Steam game %(name)s (%(appid)s): %(error)s")
                % {"name": name, "appid": appid, "error": e}
            )

    def _record_entitlement(self, igdb_game, appid):
        """Store Steam ownership as an Entitlement on the catalog work."""
        item, _created = app.models.Item.objects.get_or_create(
            media_id=str(igdb_game["media_id"]),
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            defaults={"title": igdb_game["title"], "image": igdb_game["image"]},
        )
        Entitlement.objects.get_or_create(
            user=self.user,
            source="steam",
            source_ref=appid,
            defaults={
                "work": work_for_item(item),
                "store": "steam",
                "account": self.steam_id,
                "kind": Entitlement.Kind.PURCHASE,
            },
        )

    def _queue_existing_game_update(self, game, playtime_forever, playtime_2weeks):
        """Queue updates for an existing game when Steam overwrite is used."""
        changed = False

        if game.progress != playtime_forever:
            game.progress = playtime_forever
            changed = True

        new_status = self._determine_game_status(playtime_forever, playtime_2weeks)
        if (
            game.status
            in [
                Status.PLANNING.value,
                Status.IN_PROGRESS.value,
                Status.PAUSED.value,
            ]
            and game.status != new_status
        ):
            game.status = new_status
            changed = True

        if changed:
            self.bulk_media_updates[MediaTypes.GAME.value].append(game)
            logger.debug("Queued Steam update for existing game %s", game)

    def _sync_existing_game(self, game, playtime_forever, playtime_2weeks):
        """Raise the playtime of an existing game and move its status forward.

        The playtime tracked in Yamtrack can include time played outside Steam,
        so it is never lowered.
        """
        status = self._determine_game_status(playtime_forever, playtime_2weeks)
        changed = helpers.sync_existing_media(
            game,
            {"progress": playtime_forever, "status": status},
        )

        # Planned games that were played but not recently are paused, like in a
        # fresh import, as paused isn't a status an import moves forward to
        if (
            game.status == Status.PLANNING.value
            and status == Status.PAUSED.value
            and status not in helpers.undone(game)["status"]
        ):
            game.status = status
            changed = True

        if changed:
            self.bulk_media_updates[MediaTypes.GAME.value].append(game)
            logger.debug("Queued Steam sync for existing game %s", game)

    def _determine_game_status(self, playtime_forever, playtime_2weeks):
        """Determine game status based on Steam playtime data.

        Args:
            playtime_forever (int): Total playtime in minutes
            playtime_2weeks (int): Playtime in last 2 weeks in minutes

        Returns:
            str: Status value from Status choices
        """
        # Games with no playtime are considered "Planning"
        if playtime_forever == 0:
            return Status.PLANNING.value

        # Games played in the last 2 weeks are "In Progress"
        if playtime_2weeks > 0:
            return Status.IN_PROGRESS.value

        # Games with total playtime but no recent activity are "On Hold"
        return Status.PAUSED.value

    def _match_with_igdb(self, game_name, steam_appid):
        """Try to match Steam game with IGDB using External Game endpoint."""
        # Try to find IGDB game by Steam App ID using external_game endpoint

        igdb_game_id = external_game(steam_appid, ExternalGameSource.STEAM)

        if not igdb_game_id:
            return None

        # Get the game details using the IGDB ID
        game_details = services.get_media_metadata(
            MediaTypes.GAME.value,
            str(igdb_game_id),
            Sources.IGDB.value,
        )

        logger.debug(
            "Matched Steam game %s (appid: %s) with IGDB ID %s via external_game",
            game_name,
            steam_appid,
            igdb_game_id,
        )
        return {
            "media_id": igdb_game_id,
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "title": game_details.get("title", game_name),
            "image": game_details["image"],
        }
