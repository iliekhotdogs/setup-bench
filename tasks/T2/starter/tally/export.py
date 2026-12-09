"""CSV and JSON export of entries."""

import csv
import io
import json
from datetime import datetime
from typing import Iterable

from .models import Entry
from .timeparse import format_dt

CSV_FIELDS = ("id", "project", "start", "end", "minutes", "note", "tags")


def to_csv(entries: Iterable[Entry], now: datetime) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_FIELDS)
    for e in entries:
        writer.writerow([
            e.id,
            e.project,
            format_dt(e.start),
            format_dt(e.end) if e.end else "",
            int(e.seconds(now) // 60),
            e.note,
            " ".join(e.tags),
        ])
    return buf.getvalue()


def to_json(entries: Iterable[Entry], now: datetime) -> str:
    rows = []
    for e in entries:
        data = e.to_dict()
        data["minutes"] = int(e.seconds(now) // 60)
        rows.append(data)
    return json.dumps(rows, indent=2) + "\n"
