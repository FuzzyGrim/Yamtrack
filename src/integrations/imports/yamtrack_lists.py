import logging
from collections import Counter
from csv import DictReader
from io import StringIO

from django.db import transaction
from django.utils.translation import gettext as _

from app.models import Item, MediaTypes, Sources
from app.providers import services
from app.templatetags import app_tags
from integrations.exports import LIST_ROW_TYPE
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError, MediaImportUnexpectedError
from lists.forms import CustomListForm, get_list_update_form
from lists.models import CustomList

logger = logging.getLogger(__name__)


def importer(file, user, mode):
    """Import custom lists from CSV file using the class-based importer."""
    csv_importer = YamtrackListsImporter(file, user, mode)
    return csv_importer.import_data()


class YamtrackListsImporter:
    """Class to handle importing custom lists from CSV files."""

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

        # Track the IDs of manual media by title, for the rows without one. Items in
        # lists may not be tracked, so the ones in the user's lists count as well
        self.manual_ids = helpers.get_manual_ids(helpers.get_existing_media(user))
        for item in Item.objects.filter(
            custom_lists__owner=user,
            source=Sources.MANUAL.value,
        ):
            media_type = item.media_type
            if media_type in (MediaTypes.SEASON.value, MediaTypes.EPISODE.value):
                media_type = MediaTypes.TV.value
            self.manual_ids.setdefault((media_type, item.title), item.media_id)

        # Track the lists in the file by name, with their description and items
        self.lists = {}

        logger.info(
            "Initialized Yamtrack lists CSV importer for user %s with mode %s",
            user.username,
            mode,
        )

    def import_data(self):
        """Import all custom lists from the CSV file."""
        try:
            decoded_file = self.file.read().decode("utf-8")
        except UnicodeDecodeError as e:
            msg = _("Invalid file format. Please upload a CSV file.")
            raise MediaImportError(msg) from e

        reader = DictReader(StringIO(decoded_file, newline=""))

        for row in reader:
            try:
                self._process_row(row)
            except services.ProviderAPIError as error:
                error_msg = _(
                    "Error processing entry with ID %(media_id)s "
                    "(%(media_type)s): %(error)s"
                ) % {
                    "media_id": row["media_id"],
                    "media_type": app_tags.media_type_readable(row["media_type"]),
                    "error": error,
                }
                self.warnings.append(error_msg)
                continue
            except MediaImportError as error:
                self.warnings.append(str(error))
                continue
            except Exception as error:
                error_msg = _("Error processing entry: %(row)s") % {"row": row}
                raise MediaImportUnexpectedError(error_msg) from error

        imported_counts = self._save_lists()

        deduplicated_messages = "\n".join(dict.fromkeys(self.warnings))
        return imported_counts, deduplicated_messages

    def _process_row(self, row):
        """Process a single row from the CSV file."""
        # The list form strips names, so lists are matched by the stripped one
        name = row["list_name"].strip()
        if not name:
            self.warnings.append(_("Missing list name: %(row)s") % {"row": row})
            return

        if row["media_type"] == LIST_ROW_TYPE:
            self.lists.setdefault(
                name,
                {"description": row["list_description"], "items": []},
            )
            return

        # Items depend on their list, so its row has to be before them
        custom_list = self.lists.get(name)
        if custom_list is None:
            self.warnings.append(
                _("Missing list row for %(list_name)s: %(row)s")
                % {"list_name": name, "row": row},
            )
            return

        custom_list["items"].append(self._get_item(row))

    def _get_item(self, row):
        """Return the item of the row."""
        season_number = (
            int(row["season_number"]) if row["season_number"] != "" else None
        )
        episode_number = (
            int(row["episode_number"]) if row["episode_number"] != "" else None
        )

        # Rows without an ID get one from the metadata, even if they have a title and
        # an image, as they would all share the same item otherwise
        if row.get("media_id", "") == "" or row["title"] == "" or row["image"] == "":
            helpers.handle_missing_metadata(
                row,
                row["media_type"],
                season_number,
                episode_number,
                self.user,
                self.manual_ids,
            )

        # Items are shared between users, so never replace the metadata of existing
        # ones with the file's
        item, _created = Item.objects.get_or_create(
            media_id=row["media_id"],
            source=row["source"],
            media_type=row["media_type"],
            season_number=season_number,
            episode_number=episode_number,
            defaults={
                "title": row["title"],
                "image": row["image"],
            },
        )
        return item

    @transaction.atomic
    def _save_lists(self):
        """Save the lists in the file, return the imported counts."""
        existing_lists = {
            custom_list.name: custom_list
            for custom_list in CustomList.objects.filter(owner=self.user)
        }
        imported_counts = Counter()

        for name, values in self.lists.items():
            custom_list = existing_lists.get(name)

            if custom_list is None or self.mode == "overwrite":
                changes = {"name": name, "description": values["description"]}
                form = (
                    CustomListForm(changes, owner=self.user)
                    if custom_list is None
                    else get_list_update_form(custom_list, self.user, changes)
                )
                if not form.is_valid():
                    error_msg = _("%(title)s (%(media_type)s): %(errors)s") % {
                        "title": name,
                        "media_type": LIST_ROW_TYPE,
                        "errors": form.errors.as_json(),
                    }
                    self.warnings.append(error_msg)
                    logger.error(error_msg)
                    continue

                custom_list = form.save()
                # Only has items when an existing list is overwritten
                custom_list.items.clear()
                imported_counts[LIST_ROW_TYPE] += 1

            for item in values["items"]:
                # Items already in the list are not added again
                if custom_list.add_item(item) is not None:
                    imported_counts[item.media_type] += 1

        return imported_counts
