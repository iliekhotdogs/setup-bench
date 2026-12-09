"""Command line interface.

Exit codes: 0 success, 1 the command could not be carried out (state conflict,
unknown entry), 2 bad arguments (unreadable dates, durations, names).
"""

import argparse
import csv
import io
import json
import sys
from typing import List, Optional

from . import clock
from .billing import build_invoice, format_cents, mark, parse_amount
from .core import Tracker, TrackerError
from .export import to_csv, to_json
from .report import by_day, by_project, by_tag, render_summary, render_table
from .store import Store, StoreError
from .timeparse import ParseError, format_dt, format_duration, parse_date, parse_duration, parse_when


class UsageError(Exception):
    pass


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tally", description="Track where your time goes.")
    p.add_argument("--file", help="data file (default: $TALLY_FILE or ~/.tally.json)")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("start", help="start a timer")
    s.add_argument("project")
    s.add_argument("--note", default="")
    s.add_argument("--tag", action="append", default=[])
    s.add_argument("--at", help="start time (default: now)")

    s = sub.add_parser("stop", help="stop the running timer")
    s.add_argument("--at", help="stop time (default: now)")

    sub.add_parser("status", help="show the running timer")

    s = sub.add_parser("add", help="add a finished entry")
    s.add_argument("project")
    s.add_argument("start")
    s.add_argument("end", nargs="?")
    s.add_argument("--for", dest="duration", help="length instead of an end time, e.g. 1h30m")
    s.add_argument("--note", default="")
    s.add_argument("--tag", action="append", default=[])

    s = sub.add_parser("ls", help="list entries")
    s.add_argument("--project")
    s.add_argument("--tag")
    s.add_argument("--day", help="only entries starting on this day (YYYY-MM-DD, today, yesterday)")

    s = sub.add_parser("edit", help="change an entry")
    s.add_argument("id", type=int)
    s.add_argument("--project")
    s.add_argument("--start")
    s.add_argument("--end")
    s.add_argument("--note")
    s.add_argument("--tag", action="append")

    s = sub.add_parser("rm", help="delete an entry")
    s.add_argument("id", type=int)

    s = sub.add_parser("report", help="time totals")
    s.add_argument("--by", choices=("project", "day", "tag"), default="project")
    s.add_argument("--project")
    s.add_argument("--tag")

    s = sub.add_parser("export", help="export entries")
    s.add_argument("--format", choices=("csv", "json"), default="csv")
    s.add_argument("--project")

    s = sub.add_parser("rate", help="hourly rates")
    s.add_argument("action", choices=("set", "show", "clear"))
    s.add_argument("project")
    s.add_argument("amount", nargs="?")

    s = sub.add_parser("invoice", help="build an invoice")
    s.add_argument("project")
    s.add_argument("--from", dest="date_from", required=True)
    s.add_argument("--to", dest="date_to", required=True)
    s.add_argument("--format", choices=("text", "json", "csv"), default="text")
    s.add_argument("--mark", action="store_true")

    s = sub.add_parser("projects", help="list projects")
    s.add_argument("--all", action="store_true", help="include archived projects")

    s = sub.add_parser("project", help="manage a project")
    s.add_argument("action", choices=("add", "archive", "unarchive"))
    s.add_argument("name")
    return p


def _when(text: Optional[str], now):
    return now if text is None else parse_when(text, now)


def _cmd_start(t: Tracker, args, now) -> str:
    e = t.start(args.project, _when(args.at, now), note=args.note, tags=args.tag)
    return "Started %s at %s (#%d)" % (e.project, e.start.strftime("%H:%M"), e.id)


def _cmd_stop(t: Tracker, args, now) -> str:
    e = t.stop(_when(args.at, now))
    return "Stopped %s after %s (#%d)" % (e.project, format_duration(e.seconds(now)), e.id)


def _cmd_status(t: Tracker, args, now) -> str:
    e = t.running()
    if e is None:
        return "No timer running."
    return "Running: %s since %s (%s)" % (e.project, e.start.strftime("%H:%M"), format_duration(e.seconds(now)))


def _cmd_add(t: Tracker, args, now) -> str:
    start = parse_when(args.start, now)
    if args.duration and args.end:
        raise UsageError("give either an end time or --for, not both")
    if args.duration:
        end = start + parse_duration(args.duration)
    elif args.end:
        end = parse_when(args.end, now)
    else:
        raise UsageError("give an end time or --for DURATION")
    e = t.add(args.project, start, end, note=args.note, tags=args.tag)
    return "Added #%d %s %s (%s)" % (e.id, e.project, format_dt(e.start), format_duration(e.seconds(now)))


def _cmd_ls(t: Tracker, args, now) -> str:
    on = parse_date(args.day, now.date()) if args.day else None
    entries = t.entries(project=args.project, tag=args.tag, on=on)
    if not entries:
        return "No entries."
    rows = []
    for e in entries:
        rows.append((
            str(e.id), e.project, format_dt(e.start), format_dt(e.end) if e.end else "running",
            format_duration(e.seconds(now)), " ".join("#" + x for x in e.tags), e.note,
        ))
    return render_table(("ID", "Project", "Start", "End", "Time", "Tags", "Note"), rows, align_right=(0, 4))


def _cmd_edit(t: Tracker, args, now) -> str:
    e = t.edit(
        args.id,
        project=args.project,
        start=parse_when(args.start, now) if args.start else None,
        end=parse_when(args.end, now) if args.end else None,
        note=args.note,
        tags=args.tag,
    )
    return "Updated #%d" % e.id


def _cmd_rm(t: Tracker, args, now) -> str:
    e = t.remove(args.id)
    return "Deleted #%d (%s)" % (e.id, e.project)


def _cmd_report(t: Tracker, args, now) -> str:
    entries = t.entries(project=args.project, tag=args.tag)
    if not entries:
        return "No entries."
    if args.by == "day":
        return render_summary("Day", by_day(entries, now))
    if args.by == "tag":
        return render_summary("Tag", by_tag(entries, now))
    return render_summary("Project", by_project(entries, now))


def _cmd_export(t: Tracker, args, now) -> str:
    entries = t.entries(project=args.project)
    text = to_csv(entries, now) if args.format == "csv" else to_json(entries, now)
    return text.rstrip("\n")


def _cmd_projects(t: Tracker, args, now) -> str:
    projects = t.list_projects(include_archived=args.all)
    if not projects:
        return "No projects."
    return "\n".join(p.name + (" (archived)" if p.archived else "") for p in projects)


def _cmd_project(t: Tracker, args, now) -> str:
    if args.action == "add":
        p = t.add_project(args.name)
        return "Added project %s" % p.name
    p = t.set_archived(args.name, args.action == "archive")
    return "%s project %s" % ("Archived" if p.archived else "Unarchived", p.name)


def _cmd_rate(t: Tracker, args, now) -> str:
    if args.action == "set":
        if args.amount is None:
            raise UsageError("give an amount")
        p = t.set_rate(args.project, parse_amount(args.amount))
    elif args.amount is not None:
        raise UsageError("unexpected amount")
    elif args.action == "clear":
        p = t.set_rate(args.project, None)
    else:
        p = t.store.projects.get(args.project.lower())
        if p is None:
            raise TrackerError("no project named %r" % args.project)
    return "%s %s" % (p.name, format_cents(p.rate_cents) if p.rate_cents is not None else "(no rate)")


def _cmd_invoice(t: Tracker, args, now) -> str:
    lo, hi = parse_date(args.date_from, now.date()), parse_date(args.date_to, now.date())
    if lo > hi:
        raise UsageError("--from is later than --to")
    inv = build_invoice(t, args.project, lo, hi, now)
    if not inv.lines:
        return "Nothing to invoice."
    if args.mark:
        mark(t, inv)
    if args.format == "json":
        return json.dumps(inv.to_dict(), indent=2)
    if args.format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(("entry_id", "date", "minutes", "amount", "note"))
        for l in inv.lines:
            w.writerow((l.entry_id, l.date, l.minutes, format_cents(l.amount_cents), l.note))
        w.writerow(("total", "", inv.total_minutes, format_cents(inv.total_cents), ""))
        return buf.getvalue().rstrip("\n")
    rows = [(str(l.entry_id), l.date, str(l.minutes), format_cents(l.amount_cents), l.note) for l in inv.lines]
    rows.append(("", "Total", str(inv.total_minutes), format_cents(inv.total_cents), ""))
    head = "Invoice %s for %s, %s to %s, rate %s/h" % (inv.number or "(draft)", inv.project, lo, hi, format_cents(inv.rate_cents))
    return head + "\n" + render_table(("Entry", "Date", "Minutes", "Amount", "Note"), rows, align_right=(0, 2, 3))


COMMANDS = {
    "rate": (_cmd_rate, True),
    "invoice": (_cmd_invoice, True),
    "start": (_cmd_start, True),
    "stop": (_cmd_stop, True),
    "status": (_cmd_status, False),
    "add": (_cmd_add, True),
    "ls": (_cmd_ls, False),
    "edit": (_cmd_edit, True),
    "rm": (_cmd_rm, True),
    "report": (_cmd_report, False),
    "export": (_cmd_export, False),
    "projects": (_cmd_projects, False),
    "project": (_cmd_project, True),
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    handler, writes = COMMANDS[args.command]
    try:
        store = Store(args.file).load()
        tracker = Tracker(store)
        output = handler(tracker, args, clock.now())
        if writes and not (args.command == "invoice" and not args.mark):
            store.save()
    except (ParseError, UsageError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except (TrackerError, StoreError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    if output:
        print(output)
    return 0
