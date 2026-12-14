from unittest import mock

from django.test import TestCase, override_settings

from catalog import art
from catalog.models import ExternalId, Kind, Work


class ArtTests(TestCase):
    """SteamGridDB lookups pick the best grid and never overwrite a chosen image."""

    def _get(self, *pages):
        get = mock.Mock()
        get.return_value.json.side_effect = [
            {"success": True, "data": page} for page in pages
        ]
        return get

    @override_settings(STEAMGRIDDB_API_KEY="k")
    def test_by_steam_id_then_title_and_no_overwrite(self):
        """Steam id first, best score wins; a set image stays unless forced."""
        work = Work.objects.create(kind=Kind.GAME, title="Hades")
        ExternalId.objects.create(work=work, namespace="steam:game", value="1145360")
        grids = [{"url": "low", "score": 1}, {"url": "high", "score": 9}]
        get = self._get(grids)
        self.assertEqual(art.apply_art(work, get), "high")
        self.assertIn("/grids/steam/1145360", get.call_args.args[0])
        self.assertIsNone(art.apply_art(work, self._get(grids)))
        other = Work.objects.create(kind=Kind.GAME, title="Celeste")
        get = self._get([{"id": 5}], [{"url": "c", "score": 2}])
        self.assertEqual(art.apply_art(other, get), "c")
        with override_settings(STEAMGRIDDB_API_KEY=""), self.assertRaises(ValueError):
            art.fetch_grid(other, get)
