import unittest
from datetime import date

from subs.dates import add_months, days_inclusive
from subs.money import fmt, round_half_up


class DateTests(unittest.TestCase):
    def test_add_months(self):
        self.assertEqual(add_months(date(2026, 1, 15), 1), date(2026, 2, 15))
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(add_months(date(2026, 12, 5), 1), date(2027, 1, 5))
        self.assertEqual(add_months(date(2026, 3, 1), 14), date(2027, 5, 1))

    def test_days_inclusive(self):
        self.assertEqual(days_inclusive(date(2026, 1, 15), date(2026, 2, 14)), 31)


class MoneyTests(unittest.TestCase):
    def test_round_half_up(self):
        self.assertEqual(round_half_up(5, 2), 3)
        self.assertEqual(round_half_up(-5, 2), -3)
        self.assertEqual(round_half_up(10, 3), 3)
        self.assertEqual(round_half_up(20, 3), 7)

    def test_fmt(self):
        self.assertEqual(fmt(4900), "$49.00")
        self.assertEqual(fmt(-813), "-$8.13")


if __name__ == "__main__":
    unittest.main()
