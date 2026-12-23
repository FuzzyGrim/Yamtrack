from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog.models import BookDetail, ExternalId, Kind, Work
from ownership import mirrors
from ownership.models import Availability


def replies(*bodies):
    """Return a fake get or post that answers with each body in turn."""
    fakes = [mock.Mock(**{"json.return_value": body}) for body in bodies]
    return mock.Mock(side_effect=fakes)


class MirrorTests(TestCase):
    """Plex, Emby, Audiobookshelf and Komga against canned replies."""

    def setUp(self):
        """Create an administrator."""
        self.user = get_user_model().objects.create_superuser("m", password="p")  # noqa: S106

    def film(self):
        """Return a film known by its TMDB id."""
        work = Work.objects.create(kind=Kind.MOVIE, title="Dune")
        ExternalId.objects.create(work=work, namespace="tmdb:movie", value="438631")
        return work

    @override_settings(PLEX_URL="http://plex/", PLEX_TOKEN="t")  # noqa: S106
    def test_plex(self):
        """Sections are read page by page and matched by TMDB id."""
        work = self.film()
        get = replies(
            {"MediaContainer": {"Directory": [{"key": "1", "type": "movie"}]}},
            {
                "MediaContainer": {
                    "totalSize": 1,
                    "Metadata": [{"ratingKey": "7", "Guid": [{"id": "tmdb://438631"}]}],
                }
            },
        )
        items = mirrors.plex_items(get)
        self.assertEqual(get.call_args.kwargs["params"], {"includeGuids": 1})
        mirrors.mirror_plex(self.user, items, lists=False)
        row = Availability.objects.get()
        self.assertEqual(
            (row.system, row.system_item_id, row.work), ("plex", "7", work)
        )

    @override_settings(EMBY_URL="http://emby/emby", EMBY_API_KEY="k")
    def test_emby(self):
        """The address may or may not end in /emby."""
        work = self.film()
        get = replies(
            {"Items": [{"Id": "9", "Type": "Movie", "ProviderIds": {"Tmdb": "438631"}}]}
        )
        items = mirrors.emby_items(get)
        self.assertEqual(get.call_args.args[0], "http://emby/emby/Items")
        mirrors.mirror_emby(self.user, items, lists=False)
        self.assertEqual(Availability.objects.get().work, work)

    @override_settings(AUDIOBOOKSHELF_URL="http://abs", AUDIOBOOKSHELF_TOKEN="t")  # noqa: S106
    def test_audiobookshelf(self):
        """Only book libraries are read; ISBN matches and new books are audiobooks."""
        work = Work.objects.create(kind=Kind.BOOK, title="Other title")
        BookDetail.objects.create(work=work, isbn="9780000000001")
        get = replies(
            {
                "libraries": [
                    {"id": "p", "mediaType": "podcast"},
                    {"id": "b", "mediaType": "book"},
                ]
            },
            {
                "results": [
                    {
                        "id": "1",
                        "media": {
                            "metadata": {"title": "Known", "isbn": "978-0000000001"}
                        },
                    },
                    {"id": "2", "media": {"metadata": {"title": "New"}}},
                ]
            },
        )
        result = mirrors.mirror_audiobookshelf(
            self.user, mirrors.audiobookshelf_books(get)
        )
        self.assertEqual((result["matched"], result["created"]), (1, 1))
        self.assertTrue(Work.objects.get(title="New").book.audiobook)

    @override_settings(KOMGA_URL="http://komga", KOMGA_API_KEY="k")
    def test_komga_and_removal(self):
        """Series become comic works; ones that leave the server are dropped."""
        post = replies({"content": [{"id": "s", "name": "Saga"}], "last": True})
        series = mirrors.komga_series(post)
        self.assertEqual(post.call_args.kwargs["headers"], {"X-API-Key": "k"})
        mirrors.mirror_komga(self.user, series)
        self.assertEqual(Availability.objects.get().work.kind, Kind.COMIC)
        self.assertEqual(mirrors.mirror_komga(self.user, [])["removed"], 1)

    @override_settings(KOMGA_URL="http://komga", KOMGA_API_KEY="k")
    def test_servers_page(self):
        """The page lists every server and syncs only for an administrator."""
        url = reverse("ml_servers")
        self.client.force_login(self.user)
        self.assertContains(self.client.get(url), "Audiobookshelf")
        with mock.patch.object(mirrors, "komga_series", return_value=[]) as fetch:
            self.client.post(url, {"system": "komga"})
            fetch.assert_called_once()
            plain = get_user_model().objects.create_user("u", password="p")  # noqa: S106
            self.client.force_login(plain)
            self.client.post(url, {"system": "komga"})
            fetch.assert_called_once()
