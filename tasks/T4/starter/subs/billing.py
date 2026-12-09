"""Billing periods, renewals and cancellation.

A subscription renews monthly on its anchor day. Period ``k`` starts on
``add_months(anchor, k)``.
"""

from datetime import date
from typing import Tuple

from . import payments
from .dates import add_months, day_before, days_inclusive
from .models import Invoice, Line, Subscription
from .plans import get_plan


class BillingError(Exception):
    pass


def current_period(sub: Subscription, on: date) -> Tuple[date, date]:
    """The billing period containing ``on`` as ``(start, end)``.

    Note: ``end`` is exclusive - the period runs up to but not including
    ``end``, so the number of days is ``(end - start).days``.
    """
    if on < sub.anchor:
        raise BillingError("date %s is before the subscription started" % on)
    k = 0
    while add_months(sub.anchor, k + 1) <= on:
        k += 1
    start = add_months(sub.anchor, k)
    end = day_before(add_months(sub.anchor, k + 1))
    return start, end


def period_days(sub: Subscription, on: date) -> int:
    start, end = current_period(sub, on)
    return days_inclusive(start, end)


def apply_credit(sub: Subscription, invoice: Invoice) -> None:
    """Use account credit against a positive invoice."""
    due = invoice.subtotal_cents
    if due <= 0 or sub.credit_cents <= 0:
        return
    used = min(due, sub.credit_cents)
    sub.credit_cents -= used
    invoice.credit_applied_cents = used


def issue_credit(sub: Subscription, cents: int) -> None:
    """Money we owe the customer goes to account credit (docs/POLICY.md)."""
    if cents < 0:
        raise ValueError("credit must be positive")
    sub.credit_cents += cents


def renewal_invoice(sub: Subscription, on: date) -> Invoice:
    """Invoice for the period starting on ``on`` (must be a period start)."""
    if sub.status == "cancelled":
        raise BillingError("subscription %d is cancelled" % sub.id)
    start, end = current_period(sub, on)
    if start != on:
        raise BillingError("%s is not a renewal date (period starts %s)" % (on, start))
    plan = get_plan(sub.plan)
    inv = Invoice(sub.id, on, [Line("%s plan %s to %s" % (plan.name, start, end), plan.monthly_cents)])
    apply_credit(sub, inv)
    return inv


def collect(sub: Subscription, invoice: Invoice) -> None:
    """Charge what is due, or bank a negative total as account credit."""
    if invoice.total_cents > 0:
        payments.charge_card(sub.customer, invoice.total_cents)
    elif invoice.total_cents < 0:
        issue_credit(sub, -invoice.total_cents)


def cancel(sub: Subscription, on: date) -> date:
    """Cancel at the end of the current period. No refund for the rest of it."""
    if sub.status != "active":
        raise BillingError("subscription %d is not active" % sub.id)
    _, end = current_period(sub, on)
    sub.status = "cancelling"
    sub.cancel_on = end
    return end
