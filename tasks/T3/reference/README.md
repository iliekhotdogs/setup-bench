# tally

A small command line time tracker. Python 3.9+, standard library only.

```
python3 -m tally start website --note "landing page" --tag design
python3 -m tally stop
python3 -m tally add website "yesterday 14:00" --for 1h30m
python3 -m tally ls --day today
python3 -m tally report --by day
python3 -m tally export --format csv > hours.csv
```

## Data

Entries live in one JSON file: `$TALLY_FILE`, or `~/.tally.json`, or the path
given with `--file`. Times are naive local times stored to the second.
Entries may not overlap, and at most one timer runs at a time.

For tests and demos, set `TALLY_NOW=2026-03-02T09:30` to freeze the clock.

## Commands

| Command | What it does |
|---|---|
| `start PROJECT [--note] [--tag T] [--at WHEN]` | start a timer (creates the project if needed) |
| `stop [--at WHEN]` | stop the running timer |
| `status` | show the running timer |
| `add PROJECT START (END \| --for DURATION)` | add a finished entry |
| `ls [--project] [--tag] [--day DATE]` | list entries |
| `edit ID [--project] [--start] [--end] [--note] [--tag]` | change an entry |
| `rm ID` | delete an entry |
| `report [--by project\|day\|tag] [--project] [--tag]` | totals per project, day or tag |
| `export [--format csv\|json] [--project]` | dump entries |
| `projects [--all]` | list projects |
| `project add\|archive\|unarchive NAME` | manage projects |

`WHEN` accepts `2026-03-01 09:00`, `09:00` (today), `yesterday 17:30` or `-15m`.
`DURATION` accepts `1h30m`, `90m`, `1.5h` or a bare number of minutes.

Report times are shown as `Hh MMm`; partial minutes are dropped.

## Exit codes

* `0` success
* `1` the command could not be carried out (a timer is already running, unknown entry, overlap)
* `2` bad arguments (unreadable date, time, duration or project name)

## Development

```
python3 -m unittest discover -s tests
```

Code map: `tally/cli.py` (argument parsing, output) calls `tally/core.py`
(`Tracker`, all rules) which works on `tally/store.py` (`Store`, the JSON
file) and `tally/models.py`. `tally/report.py` builds summaries and tables,
`tally/export.py` CSV/JSON, `tally/timeparse.py` parsing and formatting.

## Invoicing

`tally rate set PROJECT 85.50` / `rate show PROJECT` / `rate clear PROJECT` manage hourly rates (stored as cents).

`tally invoice PROJECT --from DATE --to DATE [--format text|json|csv] [--mark]` bills finished,
not-yet-invoiced entries that start in the range. Each entry rounds up to 6 minutes; each line is
rounded half up to the cent. `--mark` assigns `INV-0001`, ... and locks the entries.

Data file version 2 adds `rate_cents` and entry `invoice`; version 1 files are upgraded on save.
