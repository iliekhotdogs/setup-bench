"""Invoice calculation."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Optional

from .core import Tracker, TrackerError
from .timeparse import ParseError

_AMOUNT_RE = re.compile(r"^(\d+)(?:\.(\d{1,2}))?$")


def parse_amount(text: str) -> int:
    """'85.5' -> 8550 cents. Positive, at most two decimals."""
    m = _AMOUNT_RE.match(text.strip())
    if not m:
        raise ParseError("invalid amount %r (use e.g. 85 or 85.50)" % text)
    cents = int(m.group(1)) * 100 + int((m.group(2) or "0").ljust(2, "0"))
    if cents <= 0:
        raise ParseError("amount must be positive")
    return cents


def format_cents(cents: int) -> str:
    return "%d.%02d" % divmod(cents, 100)


def billable_minutes(seconds: float) -> int:
    blocks = -(-int(seconds) // 360)  # ceil to 6-minute blocks
    return blocks * 6


@dataclass
class Line:
    entry_id: int
    date: str
    minutes: int
    amount_cents: int
    note: str


@dataclass
class Invoice:
    project: str
    date_from: date
    date_to: date
    rate_cents: int
    lines: List[Line] = field(default_factory=list)
    number: Optional[str] = None

    @property
    def total_minutes(self) -> int:
        return sum(l.minutes for l in self.lines)

    @property
    def total_cents(self) -> int:
        return sum(l.amount_cents for l in self.lines)

    def to_dict(self):
        return {
            "project": self.project, "from": self.date_from.isoformat(), "to": self.date_to.isoformat(),
            "rate_cents": self.rate_cents, "invoice": self.number,
            "lines": [l.__dict__.copy() for l in self.lines],
            "total_minutes": self.total_minutes, "total_cents": self.total_cents,
        }


def build_invoice(tracker: Tracker, project: str, date_from: date, date_to: date, now: datetime) -> Invoice:
    proj = tracker.store.projects.get(project.strip().lower())
    if proj is None:
        raise TrackerError("no project named %r" % project)
    if proj.rate_cents is None:
        raise TrackerError("project %r has no rate; set one with `tally rate set %s AMOUNT`" % (proj.name, proj.name))
    inv = Invoice(proj.name, date_from, date_to, proj.rate_cents)
    for e in tracker.entries(project=proj.name):
        if e.running or e.invoice or not (date_from <= e.start.date() <= date_to):
            continue
        minutes = billable_minutes(e.seconds(now))
        amount = (proj.rate_cents * minutes * 2 + 60) // 120  # half up
        inv.lines.append(Line(e.id, e.start.date().isoformat(), minutes, amount, e.note))
    return inv


def mark(tracker: Tracker, inv: Invoice) -> str:
    store = tracker.store
    inv.number = "INV-%04d" % store.next_invoice
    store.next_invoice += 1
    for line in inv.lines:
        store.get_entry(line.entry_id).invoice = inv.number
    return inv.number
