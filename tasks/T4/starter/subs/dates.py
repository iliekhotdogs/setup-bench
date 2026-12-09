"""Calendar helpers for billing periods."""

import calendar
from datetime import date, timedelta


def add_months(d: date, n: int) -> date:
    """Same day ``n`` months later, clamped to the end of shorter months.

    add_months(2026-01-31, 1) == 2026-02-28
    """
    month = d.month + n
    year = d.year + month // 12
    month = month % 12 or 12
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def days_inclusive(start: date, end: date) -> int:
    return (end - start).days + 1


def day_before(d: date) -> date:
    return d - timedelta(days=1)
