"""The one place tally asks for the current time.

Set ``TALLY_NOW`` (ISO format, e.g. ``2026-03-02T09:30``) to freeze the clock;
tests and demos rely on this.
"""

import os
from datetime import datetime


def now() -> datetime:
    frozen = os.environ.get("TALLY_NOW")
    if frozen:
        return datetime.fromisoformat(frozen)
    return datetime.now().replace(microsecond=0)
