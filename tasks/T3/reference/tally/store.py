"""JSON file storage.

The data file lives at ``$TALLY_FILE`` or ``~/.tally.json``. Writes go to a
temporary file first and are renamed into place so a crash never leaves a
half-written file.
"""

import json
import os
import tempfile
from typing import Dict, List, Optional

from .models import Entry, Project

SCHEMA_VERSION = 2


class StoreError(Exception):
    pass


def default_path() -> str:
    return os.environ.get("TALLY_FILE") or os.path.expanduser("~/.tally.json")


class Store:
    def __init__(self, path: Optional[str] = None):
        self.path = path or default_path()
        self.projects: Dict[str, Project] = {}
        self.entries: List[Entry] = []
        self.next_id = 1
        self.next_invoice = 1

    # -- persistence -------------------------------------------------------

    def load(self) -> "Store":
        if not os.path.exists(self.path):
            return self
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise StoreError("data file %s is not valid JSON: %s" % (self.path, exc))
        version = data.get("version", 1)
        if version not in (1, SCHEMA_VERSION):  # v1 has no rates or invoices; upgraded on save
            raise StoreError("data file %s has unsupported version %r" % (self.path, version))
        self.projects = {
            name: Project.from_dict(name, pdata) for name, pdata in data.get("projects", {}).items()
        }
        self.entries = [Entry.from_dict(e) for e in data.get("entries", [])]
        self.next_id = int(data.get("next_id", 1))
        self.next_invoice = int(data.get("next_invoice", 1))
        if self.entries:
            self.next_id = max(self.next_id, max(e.id for e in self.entries) + 1)
        return self

    def to_dict(self) -> Dict:
        return {
            "version": SCHEMA_VERSION,
            "next_id": self.next_id,
            "next_invoice": self.next_invoice,
            "projects": {name: p.to_dict() for name, p in sorted(self.projects.items())},
            "entries": [e.to_dict() for e in sorted(self.entries, key=lambda e: e.id)],
        }

    def save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tally-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, indent=2, sort_keys=False)
                fh.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # -- helpers -----------------------------------------------------------

    def allocate_id(self) -> int:
        value = self.next_id
        self.next_id += 1
        return value

    def get_entry(self, entry_id: int) -> Entry:
        for e in self.entries:
            if e.id == entry_id:
                return e
        raise StoreError("no entry with id %d" % entry_id)
