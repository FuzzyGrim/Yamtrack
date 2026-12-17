import datetime
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from app import statistics


@patch("app.statistics.timezone.localdate", return_value=datetime.date(2028, 2, 29))
class DateRangeTests(TestCase):
    """Test the date range of the statistics, journal and api statistics."""

    def test_defaults_to_the_last_year(self, _mock_localdate):
        """Missing dates should give the last year, clamping February 29."""
        start, end = statistics.get_date_range()

        self.assertEqual(timezone.localtime(start).date(), datetime.date(2027, 2, 28))
        self.assertEqual(timezone.localtime(end).date(), datetime.date(2028, 2, 29))

    def test_covers_whole_days(self, _mock_localdate):
        """The range should go from the start of the first day to the last one."""
        start, end = statistics.get_date_range("2025-01-01", "2025-01-31")

        self.assertEqual(timezone.localtime(start).time(), datetime.time.min)
        self.assertEqual(timezone.localtime(end).time(), datetime.time.max)

    def test_all_means_no_range(self, _mock_localdate):
        """All for both dates should mean no range."""
        self.assertEqual(statistics.get_date_range("all", "all"), (None, None))

    def test_invalid_dates_raise(self, _mock_localdate):
        """Malformed, impossible and half ranges should raise ValueError."""
        for start, end in (
            ("01/01/2025", "2025-01-31"),
            ("2024-02-30", "2025-01-31"),
            ("all", "2025-01-31"),
        ):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                statistics.get_date_range(start, end)
