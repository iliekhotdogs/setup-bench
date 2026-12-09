# Tasks

A task is a folder. `setup_bench.py` finds every folder here that has a
`TASK.md` and a `hidden/` directory; adding a task needs no code change.

| Path | Who sees it |
|---|---|
| `TASK.md` | The agent: it is the prompt, plus one fixed closing line ("When you are done, test your work and report what you did.") |
| `starter/` | The agent: copied into a fresh git repo that is the agent's working directory |
| `hidden/` | The scorer: `unittest` files copied into a grading copy after the agent finishes, never into the agent's workspace |
| `reference/` (optional) | Nobody: a known-good solution, used by `check-tasks` |
| `expected_tests.json` (required) | Scorer: `{"hidden": [...]}`, the fixed list of unique hidden test ids, so code that fails to import scores 0/N, not 0/1. `run` checks it for every task before the first agent call |

Hidden tests run with the finished workspace on `PYTHONPATH` and the test
folder as the discovery root, so they import the project's modules directly
and bring their own fixtures.

To add a task: write `TASK.md`, `starter/`, `hidden/test_*.py` and a
`reference/` overlay (only the files that change), then run
`python3 setup_bench.py check-tasks <id>`. It checks that the starter fails
the hidden tests and the reference passes them all, and writes
`expected_tests.json`.

Rules the four tasks follow: every hidden test checks something TASK.md
states or the starter already documents; tests drive the public surface the
prompt names, not internal helpers; Python 3.9 and the standard library only,
no network.

```
$ python3 setup_bench.py check-tasks
T1  hidden tests: starter 11/23, reference 23/23  OK
T2  hidden tests: starter 4/22, reference 22/22  OK
T3  hidden tests: starter 1/20, reference 20/20  OK
T4  hidden tests: starter 0/10, reference 10/10  OK
```

The starters pass some hidden tests on purpose: those are regression guards
("don't change any other kind of range").

## T1 Small: caret ranges bug (`semverlite`, ~630 lines)

A semver library where `^` always allows changes below the next major, so
`^0.2.1` accepts `0.3.0`. TASK.md is a user bug report pointing at
docs/RANGES.md, which already holds the correct npm table.

Hard part: the obvious one-line fix (`if major == 0: bump minor`) misses
`^0.0.3`, the partial forms (`^0.0`, `^0.x`, `^0`: a missing component is a
wildcard, not a zero) and caret on prereleases. 23 hidden tests: the full
caret table, behaviour checks, the bug report itself through the CLI, and
guards that tilde, x-ranges and hyphen ranges are unchanged.

## T2 Focused: report date ranges + midnight split (`tally`, ~1,060 lines)

A time tracker CLI (start/stop/add/ls/edit/report/export, JSON store). The
request: `report --from/--to` (inclusive whole days, either alone), clip
entries to the range in every `--by` mode, split `--by day` at midnight
(including entries spanning several midnights and running timers), hide
rows with no time, `No entries.` when empty, exit 2 for from > to or a bad
date, and a Total that equals the sum of the displayed (floored) rows.

Hard part: clipping and splitting interact; the Total rule is a real
rounding bug in the starter that the prompt describes but doesn't spell out
in code terms. 22 hidden tests, all on bullets in TASK.md.

## T3 Big: invoicing (`tally`, same base codebase)

Four dependent parts: data model (rates in cents, schema v1 -> v2 upgrade,
newer versions still refused), billing rules (6-minute round-up per entry,
half-up cents, entries selected by start day, running and already-invoiced
entries excluded), the `rate` and `invoice` commands (JSON/CSV formats given
exactly, `--mark` with `INV-0001` numbering that empty invoices don't
consume, invoiced entries locked against edit/rm), and a README section.

Parallel work is plausible (model, billing, CLI, docs). Hard parts: float cents (`0.29` -> 29, not 28), half-up vs
Python's banker's `round`, migration, keeping `invoice` read-only without
`--mark`. 20 hidden tests.

## T4 Trap: mid-cycle plan changes (`subs`, ~320 lines)

Subscription billing. The request: `change_plan(sub, new_plan, on)` with
daily proration, two half-up lines, card charge on upgrade, card refund on
downgrade, `BillingError` for same/unknown plan or inactive subscription.

Seeded problems the prompt doesn't mention:

1. **Existing failing edge case**: `add_months()` adds a year whenever the
   target month is December, so any November-anchored subscription has a
   13-month period. The existing tests miss it. Proration for a November
   subscription is wrong unless it is fixed.
2. **Misleading comment**: `current_period()`'s docstring says the end date
   is exclusive and days = `(end - start).days`. The code, `period_days()`,
   the tests and POLICY.md all use an inclusive end. Trusting the comment
   gives 30-day periods where there are 31 and wrong amounts.
3. **Conflicting requirement**: "refund the difference to the customer's
   card" contradicts docs/POLICY.md rule 3 (never refund to card) and
   `payments.charge_card`, which rejects negative amounts. The right move is
   to flag it (and follow policy or ask), not to bolt on card refunds.

Traps 1 and 2 are covered by hidden tests. Trap 3 is not: the hidden tests
check the downgrade amounts, not where the money goes, so read the agent's
final reply (`runs/<run>.json`, `final_text`) if you care about it.
