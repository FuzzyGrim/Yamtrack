from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from app import attachments


class VoiceNoteTests(SimpleTestCase):
    """A recording is accepted by its first bytes, not its name."""

    def test_ogg_accepted_text_refused(self):
        """Ogg passes; a renamed text file does not."""
        data, kind = attachments._image(
            SimpleUploadedFile("a.ogg", b"OggS" + b"0" * 20)
        )
        self.assertEqual((kind, len(data)), ("audio/ogg", 24))
        with self.assertRaises(ValueError):
            attachments._image(SimpleUploadedFile("a.ogg", b"hello"))
