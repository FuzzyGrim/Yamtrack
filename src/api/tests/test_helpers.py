from django.test import SimpleTestCase

from api.exceptions import ApiError
from api.helpers import validate_media_path
from app.models import MediaTypes, Sources


class ValidateMediaPathTests(SimpleTestCase):
    """Validate the shared media type and source checks of the views."""

    def assert_error(self, detail, *args, **kwargs):
        """Assert that validating the path raises a bad request with the detail."""
        with self.assertRaises(ApiError) as context:
            validate_media_path(*args, **kwargs)
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(context.exception.detail, detail)

    def test_valid_path_does_not_raise(self):
        """A valid media type and source should not raise an error."""
        validate_media_path(MediaTypes.MOVIE.value)
        validate_media_path(MediaTypes.MOVIE.value, Sources.TMDB.value)
        validate_media_path(
            MediaTypes.TV.value,
            Sources.TMDB.value,
            child_type=MediaTypes.SEASON.value,
            sync=True,
        )

    def test_unsupported_media_type(self):
        """Unknown media types, and children types unless complete, are rejected."""
        self.assert_error("Unsupported media type.", "invalid")
        self.assert_error("Unsupported media type.", MediaTypes.SEASON.value)
        validate_media_path(MediaTypes.SEASON.value, complete=True)

    def test_children_require_tv(self):
        """Season and episode routes are only supported for TV shows."""
        self.assert_error(
            "Seasons are supported only for 'tv' media type.",
            MediaTypes.MOVIE.value,
            Sources.TMDB.value,
            child_type=MediaTypes.SEASON.value,
        )
        self.assert_error(
            "Episodes are supported only for 'tv' media type.",
            MediaTypes.MOVIE.value,
            Sources.TMDB.value,
            child_type=MediaTypes.EPISODE.value,
        )

    def test_invalid_source(self):
        """Sources invalid for the media type are rejected."""
        self.assert_error(
            "Cannot query `mal` for `movie` media type",
            MediaTypes.MOVIE.value,
            Sources.MAL.value,
        )
        self.assert_error(
            "Cannot sync `mal` for `movie` media type",
            MediaTypes.MOVIE.value,
            Sources.MAL.value,
            sync=True,
        )

    def test_sync_rejects_manual_source(self):
        """Manual items cannot be synced, but can be queried."""
        self.assert_error(
            "Manual items cannot be synced.",
            MediaTypes.MOVIE.value,
            Sources.MANUAL.value,
            sync=True,
        )
        validate_media_path(MediaTypes.MOVIE.value, Sources.MANUAL.value)
