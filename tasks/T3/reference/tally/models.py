"""Data model: projects and time entries."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

_TS = "%Y-%m-%dT%H:%M:%S"


def _dump_dt(value: Optional[datetime]) -> Optional[str]:
    return value.strftime(_TS) if value is not None else None


def _load_dt(value: Optional[str]) -> Optional[datetime]:
    return datetime.strptime(value, _TS) if value else None


@dataclass
class Project:
    name: str
    archived: bool = False
    rate_cents: Optional[int] = None

    def to_dict(self) -> Dict:
        data = {"archived": self.archived}
        if self.rate_cents is not None:
            data["rate_cents"] = self.rate_cents
        return data

    @classmethod
    def from_dict(cls, name: str, data: Dict) -> "Project":
        rate = data.get("rate_cents")
        return cls(name=name, archived=bool(data.get("archived", False)),
                   rate_cents=int(rate) if rate is not None else None)


@dataclass
class Entry:
    id: int
    project: str
    start: datetime
    end: Optional[datetime] = None
    note: str = ""
    tags: List[str] = field(default_factory=list)
    invoice: Optional[str] = None

    @property
    def running(self) -> bool:
        return self.end is None

    def seconds(self, now: datetime) -> float:
        """Length of the entry; a running entry counts up to ``now``."""
        end = self.end if self.end is not None else now
        return max(0.0, (end - self.start).total_seconds())

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "project": self.project,
            "start": _dump_dt(self.start),
            "end": _dump_dt(self.end),
            "note": self.note,
            "tags": list(self.tags),
            "invoice": self.invoice,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "Entry":
        return cls(
            id=int(data["id"]),
            project=data["project"],
            start=_load_dt(data["start"]),
            end=_load_dt(data.get("end")),
            note=data.get("note", ""),
            tags=list(data.get("tags", [])),
            invoice=data.get("invoice"),
        )
