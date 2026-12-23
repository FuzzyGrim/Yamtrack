"""Koito-format export."""

import json

from webapi.tests.support import BASE, WebApiCase


class ExportTests(WebApiCase):
    """The export holds only the caller's listens, in Koito's shape."""

    def test_export_shape(self):
        """One listen for ana, none of ben's."""
        response = self.client.get(BASE + "export", **self.read)
        data = json.loads(b"".join(response.streaming_content))
        self.assertEqual(data["user"], "ana")
        [item] = data["listens"]
        self.assertEqual(item["track"]["aliases"][0]["alias"], "Ana Song")
        self.assertEqual(item["artists"][0]["aliases"][0]["alias"], "Ana Artist")

    def test_export_needs_key(self):
        """Without credentials the export is refused."""
        self.assertEqual(self.client.get(BASE + "export").status_code, 401)
