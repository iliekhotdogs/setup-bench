import unittest
from datetime import date, datetime, timedelta

from tally.timeparse import (ParseError, format_duration, parse_date, parse_duration,
                             parse_when)

NOW = datetime(2026, 3, 2, 9, 30)


class DurationTests(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(parse_duration("1h30m"), timedelta(minutes=90))
        self.assertEqual(parse_duration("90m"), timedelta(minutes=90))
        self.assertEqual(parse_duration("1.5h"), timedelta(minutes=90))
        self.assertEqual(parse_duration("45"), timedelta(minutes=45))
        self.assertEqual(parse_duration("2h"), timedelta(hours=2))

    def test_bad(self):
        for bad in ("", "h", "1x", "-5m", "1h-3m"):
            with self.assertRaises(ParseError, msg=bad):
                parse_duration(bad)

    def test_format(self):
        self.assertEqual(format_duration(0), "0h 00m")
        self.assertEqual(format_duration(3599), "0h 59m")
        self.assertEqual(format_duration(7500), "2h 05m")
        self.assertEqual(format_duration(36000 + 60), "10h 01m")


class WhenTests(unittest.TestCase):
    def test_absolute(self):
        self.assertEqual(parse_when("2026-03-01 09:00", NOW), datetime(2026, 3, 1, 9))
        self.assertEqual(parse_when("2026-03-01T09:00", NOW), datetime(2026, 3, 1, 9))

    def test_relative(self):
        self.assertEqual(parse_when("08:15", NOW), datetime(2026, 3, 2, 8, 15))
        self.assertEqual(parse_when("yesterday 17:30", NOW), datetime(2026, 3, 1, 17, 30))
        self.assertEqual(parse_when("-15m", NOW), datetime(2026, 3, 2, 9, 15))

    def test_bad(self):
        for bad in ("25:00", "tomorrowish 10:00", "noon"):
            with self.assertRaises(ParseError, msg=bad):
                parse_when(bad, NOW)

    def test_date(self):
        self.assertEqual(parse_date("2026-02-28"), date(2026, 2, 28))
        self.assertEqual(parse_date("yesterday", date(2026, 3, 1)), date(2026, 2, 28))
        with self.assertRaises(ParseError):
            parse_date("2026-02-30")


if __name__ == "__main__":
    unittest.main()
