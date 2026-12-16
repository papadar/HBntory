"""The 'utc' template filter."""
import unittest
from datetime import datetime, timedelta, timezone

from base import AppTestCase


class UtcFilterTests(AppTestCase):
    def convert(self, value):
        return self.app.jinja_env.filters["utc"](value)

    def test_naive_values_are_taken_as_utc(self):
        self.assertEqual(self.convert(datetime(2026, 12, 15, 5, 20)), datetime(2026, 12, 15, 5, 20, tzinfo=timezone.utc))

    def test_aware_values_are_converted_to_utc(self):
        sydney = timezone(timedelta(hours=11))
        converted = self.convert(datetime(2026, 12, 15, 16, 20, tzinfo=sydney))
        self.assertEqual(converted, datetime(2026, 12, 15, 5, 20, tzinfo=timezone.utc))
        self.assertEqual(converted.utcoffset(), timedelta(0))


if __name__ == "__main__":
    unittest.main()
