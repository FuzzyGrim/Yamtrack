from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import BookDetail, Work
from ledger import lookup

ARXIV = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<title>A
 paper</title><published>2021-01-02T00:00:00Z</published>
<author><name>A. Author</name></author></entry></feed>"""


class LookupTests(TestCase):
    """DOI, arXiv and ISBN lookups with canned replies."""

    def setUp(self):
        """Log a user in."""
        self.user = get_user_model().objects.create_user("l", password="p")  # noqa: S106
        self.client.force_login(self.user)

    def test_identify(self):
        """Each form is recognised; a bad checksum is not an ISBN."""
        for text, expected in (
            ("https://doi.org/10.1126/Science.1", ("doi", "10.1126/science.1")),
            ("arXiv:2101.00001v2", ("arxiv", "2101.00001")),
            ("978-0-306-40615-7", ("isbn", "9780306406157")),
            ("0-306-40615-2", ("isbn", "0306406152")),
        ):
            with self.subTest(text=text):
                self.assertEqual(lookup.identify(text), expected)
        with self.assertRaises(ValueError):
            lookup.identify("9780306406158")

    def test_arxiv(self):
        """The Atom entry becomes a paper."""
        get = mock.Mock()
        get.return_value.content = ARXIV
        record = lookup.lookup("2101.00001", get)
        self.assertEqual(record["title"], "A paper")
        self.assertEqual(record["released"].year, 2021)

    def test_doi_only_follows_metadata_hosts(self):
        """A redirect to any other address is refused."""
        get = mock.Mock()
        get.return_value.status_code = 302
        get.return_value.headers = {"Location": "http://127.0.0.1/"}
        with self.assertRaises(ValueError):
            lookup.lookup("10.1000/x", get)
        get.assert_called_once()

    def test_add_from_page(self):
        """Posting adds the book once and plans it."""
        reply = mock.Mock()
        reply.json.return_value = {
            "ISBN:9780306406157": {
                "title": "Book",
                "authors": [{"name": "Writer"}],
                "number_of_pages": 200,
            }
        }
        record = lookup.lookup("9780306406157", mock.Mock(return_value=reply))
        with mock.patch.object(lookup, "lookup", return_value=record):
            for _ in range(2):
                self.client.post(reverse("ml_lookup"), {"q": "9780306406157"})
        self.assertEqual(Work.objects.count(), 1)
        self.assertEqual(BookDetail.objects.get().pages, 200)
