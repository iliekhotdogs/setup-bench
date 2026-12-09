"""Summaries and plain-text tables."""

from collections import OrderedDict
from datetime import datetime
from typing import Dict, Iterable, List, Sequence, Tuple

from .models import Entry
from .timeparse import format_duration

Row = Tuple[str, float]  # (label, seconds)


def by_project(entries: Iterable[Entry], now: datetime) -> List[Row]:
    totals: Dict[str, float] = {}
    for e in entries:
        totals[e.project] = totals.get(e.project, 0.0) + e.seconds(now)
    return sorted(totals.items())


def by_day(entries: Iterable[Entry], now: datetime) -> List[Row]:
    """Total seconds per calendar day (``YYYY-MM-DD``), keyed by start day."""
    totals: Dict[str, float] = OrderedDict()
    for e in sorted(entries, key=lambda e: e.start):
        key = e.start.date().isoformat()
        totals[key] = totals.get(key, 0.0) + e.seconds(now)
    return list(totals.items())


def by_tag(entries: Iterable[Entry], now: datetime) -> List[Row]:
    """Seconds per tag. An entry with several tags counts toward each of them."""
    totals: Dict[str, float] = {}
    for e in entries:
        for tag in e.tags or ["(untagged)"]:
            totals[tag] = totals.get(tag, 0.0) + e.seconds(now)
    return sorted(totals.items())


def render_table(header: Sequence[str], rows: List[Sequence[str]], align_right=(1,)) -> str:
    widths = [len(h) for h in header]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines = []
    for row in [header] + list(rows):
        cells = []
        for i, cell in enumerate(row):
            if i in align_right:
                cells.append(cell.rjust(widths[i]))
            else:
                cells.append(cell.ljust(widths[i]))
        lines.append("  ".join(cells).rstrip())
    return "\n".join(lines)


def render_summary(title: str, rows: List[Row]) -> str:
    """A two-column table with a Total line, e.g.::

        Project    Time
        alpha    2h 05m
        beta     0h 45m
        Total    2h 50m
    """
    total = sum(seconds for _, seconds in rows)
    body = [(label, format_duration(seconds)) for label, seconds in rows]
    body.append(("Total", format_duration(total)))
    return render_table((title, "Time"), body)
