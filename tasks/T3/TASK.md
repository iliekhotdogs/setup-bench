# Invoicing for tally

We bill our clients from the hours in tally, and right now that means copying
numbers into a spreadsheet by hand. Please build invoicing into tally, end to
end: per-project rates, invoice calculation, the commands, and docs.

## 1. Rates (data model)

- Each project can have an hourly rate. Store it as integer cents under the
  project in the data file: `"projects": {"alpha": {"archived": false, "rate_cents": 8550}}`.
  A project without a rate has no `rate_cents` key (or `null`).
- New commands:
  - `tally rate set PROJECT AMOUNT`: `AMOUNT` is a positive decimal with at most
    two decimal places, e.g. `85`, `85.5`, `85.50`, `0.29`. Anything else
    (zero, negative, three decimals, not a number) is a bad argument: exit 2.
    Creates the project if it doesn't exist yet.
  - `tally rate show PROJECT`: prints `PROJECT AMOUNT` with two decimals, e.g.
    `alpha 85.50`, or `alpha (no rate)`.
  - `tally rate clear PROJECT`: removes the rate.
- The data file format changes, so bump it to version 2. Existing version 1
  files (no rates, no invoices) must keep working: they load fine and are
  written back as version 2 the next time tally saves. Files from a version
  newer than tally understands must still be refused (exit 1), as today.

## 2. Invoice rules

An invoice covers one project and a date range `--from DATE --to DATE` (same
date forms as `ls --day`; both days inclusive).

- **Billable entries:** finished entries (not a running timer) of that project
  whose *start* falls on a day in the range, and that are not already on an
  invoice. An entry that starts inside the range is billed in full even if it
  ends after it.
- **Billable minutes per entry:** the entry's length rounded *up* to the next
  6 minutes (tenth of an hour). 60:00 bills 60, 60:01 bills 66, 0:01 bills 6.
- **Line amount:** `rate_cents × billable_minutes / 60`, rounded half up to a
  whole cent (so 250.5 cents is 251, not 250).
- **Total:** sum of the line amounts; total minutes is the sum of billable minutes.
- Lines are ordered by entry start time.

## 3. The `invoice` command

`tally invoice PROJECT --from DATE --to DATE [--format text|json|csv] [--mark]`

- `--format json` prints exactly one JSON object:
  ```json
  {"project": "alpha", "from": "2026-03-01", "to": "2026-03-31",
   "rate_cents": 8550, "invoice": null,
   "lines": [{"entry_id": 3, "date": "2026-03-02", "minutes": 66,
              "amount_cents": 9405, "note": "kickoff"}],
   "total_minutes": 66, "total_cents": 9405}
  ```
  `date` is the entry's start day.
- `--format csv` prints a header `entry_id,date,minutes,amount,note`, one row
  per line with `amount` as a decimal string like `94.05`, then a final row
  `total,,<total minutes>,<total amount>,`.
- `--format text` (the default) is for humans; make it readable and include
  the total amount.
- `--mark` records the invoice: it gets the next invoice number (`INV-0001`,
  `INV-0002`, ...), every billed entry gets `"invoice": "INV-0001"` in the data
  file, and the JSON output's `"invoice"` field shows the number. Marked
  entries are never billed again. Without `--mark` nothing is saved and
  `"invoice"` is `null`.
- An invoiced entry is locked: `tally edit` and `tally rm` on it must refuse
  (exit 1) and say why.
- If there is nothing billable, print `Nothing to invoice.` and exit 0 (in any
  format). That does not use up an invoice number.
- A project with no rate, or a project that doesn't exist, is an error: exit 1
  with a message naming the project. `--from` later than `--to` exits 2.

## 4. Docs

Add an `## Invoicing` section to the README covering rates, the `invoice`
command, the rounding rules and the data file version change.

Constraints: Python 3.9, standard library only. Tests run with
`python3 -m unittest discover -s tests`. Existing behaviour and tests must keep
working. Add tests for the new behaviour.
