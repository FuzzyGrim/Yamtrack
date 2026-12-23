"""Import the diary.csv (or reviews.csv) of a Letterboxd data export.

The columns (Date, Name, Year, Letterboxd URI, Rating, Rewatch, Tags, Watched Date)
were read off a real export file. Films are matched on TMDB by name and year. Only
files with "Watched Date" are taken: watched.csv and watchlist.csv look alike, and a
watchlist must never land as watched.
"""

import csv
import io
from collections import defaultdict
from datetime import datetime

from django.utils import timezone
from django.utils.translation import gettext as _

from app.models import Item, MediaTypes, Movie, Sources, Status
from app.providers import services
from integrations.imports import helpers
from integrations.imports.helpers import MediaImportError

REQUIRED = {"Name", "Year", "Watched Date"}


def _match(name, year):
    """Return the TMDB film of this name and year, or None."""
    results = services.search(MediaTypes.MOVIE.value, name, 1, Sources.TMDB.value)
    return next(
        (r for r in results["results"] if str(r.get("release_year")) == year), None
    )


def importer(file, user, mode):
    """Import watches from a Letterboxd diary export."""
    try:
        reader = csv.DictReader(io.StringIO(file.read().decode("utf-8-sig")))
    except UnicodeDecodeError as e:
        msg = _("Invalid file format. Please upload a CSV file.")
        raise MediaImportError(msg) from e
    if not REQUIRED.issubset(reader.fieldnames or []):
        msg = _("Upload diary.csv or reviews.csv from your Letterboxd export.")
        raise MediaImportError(msg)

    existing = helpers.get_existing_media(user)
    to_delete = defaultdict(lambda: defaultdict(set))
    bulk = defaultdict(list)
    warnings, films = [], {}
    movie = MediaTypes.MOVIE.value

    for row in reader:
        key = (row["Name"], row["Year"])
        try:
            if key not in films:
                films[key] = _match(*key)
            day = datetime.strptime(row["Watched Date"], "%Y-%m-%d").replace(
                tzinfo=timezone.get_current_timezone()
            )
            # Letterboxd rates 0.5 to 5 stars, scores here run 0 to 10
            score = float(row["Rating"]) * 2 if row.get("Rating") else None
        except (services.ProviderAPIError, ValueError) as error:
            warnings.append(f"{key[0]} ({key[1]}): {error}")
            continue
        film = films[key]
        if film is None:
            warnings.append(
                _("%(title)s (%(year)s): not found on TMDB.")
                % {"title": key[0], "year": key[1]}
            )
            continue
        media_id = str(film["media_id"])
        if not helpers.should_process_media(
            existing, to_delete, movie, Sources.TMDB.value, media_id, mode
        ):
            continue
        item, _created = Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=movie,
            defaults={"title": film["title"], "image": film["image"]},
        )
        watch = Movie(
            item=item,
            user=user,
            status=Status.COMPLETED.value,
            progress=1,
            score=score,
            end_date=day,
            notes=row.get("Review") or "",
        )
        watch._history_date = day
        bulk[movie].append(watch)

    helpers.cleanup_existing_media(to_delete, user)
    helpers.bulk_create_media(bulk, user)
    counts = {media_type: len(rows) for media_type, rows in bulk.items()}
    return counts, "\n".join(dict.fromkeys(warnings))
