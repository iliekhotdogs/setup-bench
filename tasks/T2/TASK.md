# Reports: date ranges, and late-night sessions on the right day

Two complaints about `tally report` from people using it for timesheets:

1. **Sessions past midnight land on the wrong day.** `tally report --by day`
   puts a session that runs past midnight entirely on the day it started. A
   session from 23:00 to 01:30 should show `1h 00m` on the first day and
   `1h 30m` on the next.
2. **No way to report on a period.** Everyone wants "last week" or "this
   month". Please add `--from DATE` and `--to DATE` to `tally report`.

How it should work:

- `DATE` accepts the same forms as `ls --day` (`YYYY-MM-DD`, `today`, `yesterday`).
- Both bounds are whole calendar days and inclusive: `--from 2026-03-01 --to
  2026-03-07` covers 2026-03-01 00:00 up to, but not including, 2026-03-08 00:00.
  Either flag can be used on its own (open-ended on the other side).
- An entry that is only partly inside the range counts only the part inside
  it. This applies to every `--by` mode (project, day and tag).
- A running timer counts up to now, as it does today.
- `--by day` splits time at midnight whether or not a range is given. A session
  can span more than one midnight. Days are listed in date order.
- Rows (projects, days or tags) with no time inside the range are not shown.
  If nothing at all falls inside the range, print `No entries.` and exit 0.
- If `--from` is later than `--to`, print an error to stderr and exit with
  code 2, like other bad arguments. An unreadable date also exits 2.
- Rows still drop partial minutes, but the `Total` line must equal the sum of
  the rows as shown. Right now it can be a minute or two higher than the rows
  add up to, and people notice when they copy it into invoices.
- `--project` and `--tag` keep working, combined with the new flags.
- Keep the existing output format, and update the README.

Constraints: Python 3.9, standard library only. Tests run with
`python3 -m unittest discover -s tests`. Add tests for the new behaviour.
