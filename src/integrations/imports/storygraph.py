"""Import a StoryGraph library export.

The columns (Title, Authors, ISBN/UID, Read Status, Star Rating, Last Date Read,
Review ...) were read off real export files; StoryGraph publishes no description of
them. Rows are turned into the Goodreads shape, so matching and modes are shared.
"""

import csv
import io

from django.utils.translation import gettext as _

from integrations.imports import goodreads
from integrations.imports.helpers import MediaImportError

REQUIRED = {"Title", "ISBN/UID", "Read Status", "Star Rating", "Last Date Read"}


def _row(row):
    return {
        "Title": row["Title"],
        "ISBN13": row["ISBN/UID"] or row["Title"],
        "Exclusive Shelf": row["Read Status"],
        "My Rating": row["Star Rating"],
        "Date Read": (row["Last Date Read"] or "").replace("-", "/"),
        "Date Added": (row.get("Date Added") or "").replace("-", "/"),
        "Number of Pages": "",
        "Private Notes": row.get("Review") or "",
    }


def importer(file, user, mode):
    """Import media from a StoryGraph CSV export."""
    try:
        reader = csv.DictReader(io.StringIO(file.read().decode("utf-8-sig")))
    except UnicodeDecodeError as e:
        msg = _("Invalid file format. Please upload a CSV file.")
        raise MediaImportError(msg) from e
    if not REQUIRED.issubset(reader.fieldnames or []):
        msg = _("This is not a StoryGraph library export.")
        raise MediaImportError(msg)

    out = io.StringIO()
    rows = [_row(r) for r in reader]
    writer = csv.DictWriter(out, fieldnames=list(_row(dict.fromkeys(REQUIRED, ""))))
    writer.writeheader()
    writer.writerows(rows)
    return goodreads.importer(io.BytesIO(out.getvalue().encode()), user, mode)
