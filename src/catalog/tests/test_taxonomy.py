"""Book taxonomy classification."""

from django.test import SimpleTestCase

from catalog import taxonomy


class Classify(SimpleTestCase):
    """Subjects map to one taxonomy name."""

    def test_examples(self):
        """Specific kinds win over general ones."""
        self.assertEqual(taxonomy.classify(["Research paper"]), "Research paper")
        self.assertEqual(
            taxonomy.classify(["Juvenile fiction"]), "Children's story book"
        )
        self.assertEqual(taxonomy.classify(["Fantasy"]), "Fiction")
        self.assertEqual(taxonomy.classify(["History"]), "Non-fiction")

    def test_empty_is_other(self):
        """No subjects, no class."""
        self.assertEqual(taxonomy.classify([]), "Other")
        self.assertEqual(taxonomy.classify(None), "Other")

    def test_names_end_with_other(self):
        """Chips list every class and Other last."""
        self.assertEqual(taxonomy.names()[-1], "Other")
        self.assertIn("Academic", taxonomy.names())
