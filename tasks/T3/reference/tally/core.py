"""Tracker: the operations behind every command.

The CLI is a thin layer over this module; keep business rules here.
"""

import re
from datetime import date, datetime
from typing import Iterable, List, Optional

from .models import Entry, Project
from .store import Store

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")


class TrackerError(Exception):
    """A user-facing error (bad input, conflicting state)."""


def validate_project_name(name: str) -> str:
    name = name.strip().lower()
    if not _NAME_RE.match(name):
        raise TrackerError(
            "invalid project name %r: use lowercase letters, digits, '.', '_' or '-' (max 40)" % name
        )
    return name


def normalize_tags(tags: Optional[Iterable[str]]) -> List[str]:
    out: List[str] = []
    for tag in tags or []:
        tag = tag.strip().lower().lstrip("#")
        if tag and tag not in out:
            out.append(tag)
    return out


class Tracker:
    def __init__(self, store: Store):
        self.store = store

    # -- projects ------------------------------------------------------------

    def ensure_project(self, name: str) -> Project:
        name = validate_project_name(name)
        project = self.store.projects.get(name)
        if project is None:
            project = Project(name=name)
            self.store.projects[name] = project
        elif project.archived:
            raise TrackerError("project %r is archived; unarchive it first" % name)
        return project

    def add_project(self, name: str) -> Project:
        name = validate_project_name(name)
        if name in self.store.projects:
            raise TrackerError("project %r already exists" % name)
        project = Project(name=name)
        self.store.projects[name] = project
        return project

    def set_archived(self, name: str, archived: bool) -> Project:
        name = validate_project_name(name)
        project = self.store.projects.get(name)
        if project is None:
            raise TrackerError("no project named %r" % name)
        if archived and any(e.running and e.project == name for e in self.store.entries):
            raise TrackerError("stop the running timer on %r before archiving it" % name)
        project.archived = archived
        return project

    def set_rate(self, name: str, rate_cents: Optional[int]) -> Project:
        name = validate_project_name(name)
        project = self.store.projects.get(name)
        if project is None:
            if rate_cents is None:
                raise TrackerError("no project named %r" % name)
            project = self.add_project(name)
        project.rate_cents = rate_cents
        return project

    def list_projects(self, include_archived: bool = False) -> List[Project]:
        projects = sorted(self.store.projects.values(), key=lambda p: p.name)
        if include_archived:
            return projects
        return [p for p in projects if not p.archived]

    # -- timers --------------------------------------------------------------

    def running(self) -> Optional[Entry]:
        for e in self.store.entries:
            if e.running:
                return e
        return None

    def start(self, project: str, at: datetime, note: str = "", tags=None) -> Entry:
        current = self.running()
        if current is not None:
            raise TrackerError(
                "timer already running on %r since %s; stop it first"
                % (current.project, current.start.strftime("%H:%M"))
            )
        proj = self.ensure_project(project)
        self._check_overlap(at, None)
        entry = Entry(
            id=self.store.allocate_id(), project=proj.name, start=at,
            note=note.strip(), tags=normalize_tags(tags),
        )
        self.store.entries.append(entry)
        return entry

    def stop(self, at: datetime) -> Entry:
        current = self.running()
        if current is None:
            raise TrackerError("no timer is running")
        if at <= current.start:
            raise TrackerError("stop time must be after the start time (%s)" % current.start)
        current.end = at
        return current

    def add(self, project: str, start: datetime, end: datetime, note: str = "", tags=None) -> Entry:
        if end <= start:
            raise TrackerError("end must be after start")
        proj = self.ensure_project(project)
        self._check_overlap(start, end)
        entry = Entry(
            id=self.store.allocate_id(), project=proj.name, start=start, end=end,
            note=note.strip(), tags=normalize_tags(tags),
        )
        self.store.entries.append(entry)
        return entry

    def _unlocked(self, entry_id: int) -> Entry:
        entry = self.store.get_entry(entry_id)
        if entry.invoice:
            raise TrackerError("entry #%d is on invoice %s and can't be changed" % (entry.id, entry.invoice))
        return entry

    def edit(self, entry_id: int, project=None, start=None, end=None, note=None, tags=None) -> Entry:
        entry = self._unlocked(entry_id)
        new_start = start if start is not None else entry.start
        new_end = end if end is not None else entry.end
        if new_end is not None and new_end <= new_start:
            raise TrackerError("end must be after start")
        self._check_overlap(new_start, new_end, ignore_id=entry.id)
        if project is not None:
            entry.project = self.ensure_project(project).name
        entry.start, entry.end = new_start, new_end
        if note is not None:
            entry.note = note.strip()
        if tags is not None:
            entry.tags = normalize_tags(tags)
        return entry

    def remove(self, entry_id: int) -> Entry:
        entry = self._unlocked(entry_id)
        self.store.entries.remove(entry)
        return entry

    def _check_overlap(self, start: datetime, end: Optional[datetime], ignore_id: int = 0) -> None:
        for other in self.store.entries:
            if other.id == ignore_id:
                continue
            o_end = other.end or datetime.max
            n_end = end or datetime.max
            if start < o_end and other.start < n_end:
                raise TrackerError("overlaps entry #%d (%s)" % (other.id, other.project))

    # -- queries -------------------------------------------------------------

    def entries(self, project: Optional[str] = None, tag: Optional[str] = None,
                on: Optional[date] = None) -> List[Entry]:
        """Entries sorted by start time, optionally filtered.

        ``on`` keeps entries that *start* on that calendar day.
        """
        out = []
        for e in self.store.entries:
            if project is not None and e.project != project:
                continue
            if tag is not None and tag.lower().lstrip("#") not in e.tags:
                continue
            if on is not None and e.start.date() != on:
                continue
            out.append(e)
        return sorted(out, key=lambda e: (e.start, e.id))
