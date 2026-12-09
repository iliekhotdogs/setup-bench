"""Parsing and formatting of durations, dates and times.

All datetimes in tally are naive local times, stored to the second.
"""

import re
from datetime import date, datetime, timedelta
from typing import Optional

_DURATION_RE = re.compile(r"^\s*(?:(?P<h>\d+(?:\.\d+)?)h)?\s*(?:(?P<m>\d+)m)?\s*$")


class ParseError(ValueError):
    pass


def parse_duration(text: str) -> timedelta:
    """Parse ``1h30m``, ``90m``, ``1.5h`` or ``2h`` into a timedelta.

    A bare number is minutes.
    """
    text = text.strip().lower()
    if text.isdigit():
        return timedelta(minutes=int(text))
    m = _DURATION_RE.match(text)
    if not m or not (m.group("h") or m.group("m")):
        raise ParseError("cannot read duration %r (try 1h30m, 90m or 1.5h)" % text)
    hours = float(m.group("h") or 0)
    minutes = int(m.group("m") or 0)
    return timedelta(seconds=round(hours * 3600) + minutes * 60)


def parse_date(text: str, today: Optional[date] = None) -> date:
    """Parse ``YYYY-MM-DD``, ``today`` or ``yesterday``."""
    text = text.strip().lower()
    if text in ("today", "yesterday"):
        if today is None:
            raise ParseError("relative date needs a reference day")
        return today if text == "today" else today - timedelta(days=1)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ParseError("cannot read date %r (use YYYY-MM-DD)" % text)


_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_time_of_day(text: str):
    m = _TIME_RE.match(text.strip())
    if not m:
        raise ParseError("cannot read time %r (use HH:MM)" % text)
    hour, minute = int(m.group(1)), int(m.group(2))
    if hour > 23 or minute > 59:
        raise ParseError("time out of range: %r" % text)
    return hour, minute


def parse_when(text: str, now: datetime) -> datetime:
    """Parse a point in time.

    Accepted forms::

        2026-03-01T09:00   2026-03-01 09:00
        09:00              (today)
        yesterday 17:30    today 08:15
        -15m               (15 minutes before now)
    """
    text = text.strip()
    if text.startswith("-"):
        return now - parse_duration(text[1:])
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    parts = text.split()
    if len(parts) == 2:
        day = parse_date(parts[0], now.date())
        hour, minute = parse_time_of_day(parts[1])
        return datetime(day.year, day.month, day.day, hour, minute)
    if len(parts) == 1 and ":" in text:
        hour, minute = parse_time_of_day(text)
        return now.replace(hour=hour, minute=minute, second=0)
    raise ParseError("cannot read time %r" % text)


def format_duration(seconds: float) -> str:
    """Format seconds as ``2h 05m``. Partial minutes are dropped."""
    minutes = int(seconds // 60)
    return "%dh %02dm" % (minutes // 60, minutes % 60)


def format_minutes(minutes: int) -> str:
    return "%dh %02dm" % (minutes // 60, minutes % 60)


def format_dt(value: Optional[datetime]) -> str:
    if value is None:
        return "-"
    return value.strftime("%Y-%m-%d %H:%M")
