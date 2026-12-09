"""Subscriptions and invoices."""

from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional


@dataclass
class Subscription:
    id: int
    customer: str
    plan: str
    anchor: date                 # first day of the first billing period
    status: str = "active"       # active | cancelling | cancelled
    credit_cents: int = 0        # account credit, applied to future invoices
    cancel_on: Optional[date] = None


@dataclass
class Line:
    description: str
    amount_cents: int


@dataclass
class Invoice:
    subscription_id: int
    issued_on: date
    lines: List[Line] = field(default_factory=list)
    credit_applied_cents: int = 0

    @property
    def subtotal_cents(self) -> int:
        return sum(l.amount_cents for l in self.lines)

    @property
    def total_cents(self) -> int:
        """Amount due after account credit."""
        return self.subtotal_cents - self.credit_applied_cents
