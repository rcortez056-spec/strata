import unittest
from datetime import datetime, timezone

from strata.gitlog import _parse_when


class ParseWhen(unittest.TestCase):
    def test_offset_form(self):
        self.assertEqual(_parse_when("2026-12-10T12:00:00+00:00"), datetime(2026, 12, 10, 12, tzinfo=timezone.utc))

    def test_trailing_z(self):
        self.assertEqual(_parse_when("2026-12-10T12:00:00Z"), datetime(2026, 12, 10, 12, tzinfo=timezone.utc))

    def test_other_offset_is_converted_to_utc(self):
        self.assertEqual(_parse_when("2026-12-10T12:00:00+05:30"), datetime(2026, 12, 10, 6, 30, tzinfo=timezone.utc))

    def test_trailing_newline_is_ignored(self):
        self.assertEqual(_parse_when("2026-12-10T12:00:00Z\n").day, 10)

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            _parse_when("not a date")


if __name__ == "__main__":
    unittest.main()
