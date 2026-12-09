"""Summaries and plain-text tables."""

from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .models import Entry
from .timeparse import format_duration

Row = Tuple[str, float]  # (label, seconds)


Window = Tuple[Optional[datetime], Optional[datetime]]  # [lo, hi), None = open


def clipped_seconds(e: Entry, now: datetime, window: Window = (None, None)) -> float:
    lo, hi = window
    start = e.start if lo is None else max(e.start, lo)
    end = e.end if e.end is not None else now
    if hi is not None:
        end = min(end, hi)
    return max(0.0, (end - start).total_seconds())


def _nonzero(rows: Dict[str, float]) -> List[Row]:
    return [(k, v) for k, v in rows.items() if v > 0]


def by_project(entries: Iterable[Entry], now: datetime, window: Window = (None, None)) -> List[Row]:
    totals: Dict[str, float] = {}
    for e in entries:
        totals[e.project] = totals.get(e.project, 0.0) + clipped_seconds(e, now, window)
    return sorted(_nonzero(totals))


def by_day(entries: Iterable[Entry], now: datetime, window: Window = (None, None)) -> List[Row]:
    """Total seconds per calendar day (``YYYY-MM-DD``), split at midnight."""
    totals: Dict[str, float] = {}
    for e in entries:
        end = e.end if e.end is not None else now
        day = datetime.combine(e.start.date(), datetime.min.time())
        while day < end:
            nxt = day + timedelta(days=1)
            lo = day if window[0] is None else max(day, window[0])
            hi = nxt if window[1] is None else min(nxt, window[1])
            secs = clipped_seconds(e, now, (lo, hi))
            key = day.date().isoformat()
            totals[key] = totals.get(key, 0.0) + secs
            day = nxt
    return sorted(_nonzero(totals))


def by_tag(entries: Iterable[Entry], now: datetime, window: Window = (None, None)) -> List[Row]:
    """Seconds per tag. An entry with several tags counts toward each of them."""
    totals: Dict[str, float] = {}
    for e in entries:
        for tag in e.tags or ["(untagged)"]:
            totals[tag] = totals.get(tag, 0.0) + clipped_seconds(e, now, window)
    return sorted(_nonzero(totals))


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
    # Total is the sum of the rows as displayed (each row drops partial minutes).
    total = sum(int(seconds // 60) * 60 for _, seconds in rows)
    body = [(label, format_duration(seconds)) for label, seconds in rows]
    body.append(("Total", format_duration(total)))
    return render_table((title, "Time"), body)
