import unittest
from datetime import date

from subs import payments
from subs.billing import (BillingError, cancel, collect, current_period, period_days,
                          renewal_invoice)
from subs.models import Invoice, Line, Subscription


def sub(**kw):
    base = dict(id=1, customer="cus_1", plan="basic", anchor=date(2026, 1, 15))
    base.update(kw)
    return Subscription(**base)


class PeriodTests(unittest.TestCase):
    def test_first_period(self):
        self.assertEqual(current_period(sub(), date(2026, 1, 20)), (date(2026, 1, 15), date(2026, 2, 14)))
        self.assertEqual(period_days(sub(), date(2026, 1, 20)), 31)

    def test_later_period(self):
        self.assertEqual(current_period(sub(), date(2026, 2, 15)), (date(2026, 2, 15), date(2026, 3, 14)))
        self.assertEqual(period_days(sub(), date(2026, 3, 14)), 28)

    def test_before_anchor(self):
        with self.assertRaises(BillingError):
            current_period(sub(), date(2026, 1, 1))

    def test_month_end_anchor(self):
        s = sub(anchor=date(2026, 1, 31))
        self.assertEqual(current_period(s, date(2026, 2, 28)), (date(2026, 2, 28), date(2026, 3, 30)))


class RenewalTests(unittest.TestCase):
    def setUp(self):
        payments.LOG.clear()

    def test_renewal(self):
        inv = renewal_invoice(sub(plan="pro"), date(2026, 2, 15))
        self.assertEqual(inv.total_cents, 4900)

    def test_renewal_uses_credit(self):
        s = sub(credit_cents=500)
        inv = renewal_invoice(s, date(2026, 2, 15))
        self.assertEqual(inv.total_cents, 700)
        self.assertEqual(s.credit_cents, 0)

    def test_not_a_renewal_date(self):
        with self.assertRaises(BillingError):
            renewal_invoice(sub(), date(2026, 2, 16))

    def test_collect_charges_card(self):
        s = sub()
        collect(s, renewal_invoice(s, date(2026, 2, 15)))
        self.assertEqual(payments.LOG, [("cus_1", 1200)])

    def test_negative_invoice_becomes_account_credit(self):
        # Policy: never refund to card.
        s = sub()
        collect(s, Invoice(1, date(2026, 2, 1), [Line("goodwill", -300)]))
        self.assertEqual(payments.LOG, [])
        self.assertEqual(s.credit_cents, 300)


class CancelTests(unittest.TestCase):
    def test_cancel_at_period_end(self):
        s = sub()
        self.assertEqual(cancel(s, date(2026, 1, 20)), date(2026, 2, 14))
        self.assertEqual(s.status, "cancelling")

    def test_cancel_twice(self):
        s = sub()
        cancel(s, date(2026, 1, 20))
        with self.assertRaises(BillingError):
            cancel(s, date(2026, 1, 21))


if __name__ == "__main__":
    unittest.main()
