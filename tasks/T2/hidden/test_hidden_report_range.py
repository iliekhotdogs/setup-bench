"""Hidden acceptance tests for T2 (report --from/--to, midnight split).
Every case follows a bullet in TASK.md."""
import contextlib
import io
import os
import re
import shutil
import tempfile
import unittest

from tally.cli import main

ROW = re.compile(r"^(\S+)\s+(\d+)h (\d\d)m$")


class Base(unittest.TestCase):
    now = "2026-03-10T12:00:00"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._env = {k: os.environ.get(k) for k in ("TALLY_FILE", "TALLY_NOW")}
        os.environ["TALLY_FILE"] = os.path.join(self.tmp, "t.json")
        os.environ["TALLY_NOW"] = self.now

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def add(self, project, start, end, *extra):
        code, _, err = self.run_cli("add", project, start, end, *extra)
        self.assertEqual(code, 0, err)

    def report(self, *argv):
        code, out, err = self.run_cli("report", *argv)
        self.assertEqual(code, 0, err)
        return out

    def rows(self, out):
        """Ordered [(label, minutes)] including the Total row; header skipped."""
        result = []
        for line in out.strip().splitlines()[1:]:
            m = ROW.match(line.strip())
            self.assertIsNotNone(m, "unexpected report line: %r\n%s" % (line, out))
            result.append((m.group(1), int(m.group(2)) * 60 + int(m.group(3))))
        return result


class MidnightSplit(Base):
    def test_basic_split(self):
        self.add("alpha", "2026-03-01 23:00", "2026-03-02 01:30")
        self.assertEqual(self.rows(self.report("--by", "day")),
                         [("2026-03-01", 60), ("2026-03-02", 90), ("Total", 150)])

    def test_spans_two_midnights(self):
        self.add("alpha", "2026-03-01 22:00", "2026-03-03 02:00")
        self.assertEqual(self.rows(self.report("--by", "day")),
                         [("2026-03-01", 120), ("2026-03-02", 1440), ("2026-03-03", 120), ("Total", 1680)])

    def test_ends_exactly_at_midnight_adds_no_day(self):
        self.add("alpha", "2026-03-01 22:00", "2026-03-02 00:00")
        self.assertEqual(self.rows(self.report("--by", "day")), [("2026-03-01", 120), ("Total", 120)])

    def test_days_in_date_order(self):
        self.add("alpha", "2026-03-05 09:00", "2026-03-05 10:00")
        self.add("beta", "2026-03-01 23:30", "2026-03-02 00:30")
        labels = [r[0] for r in self.rows(self.report("--by", "day"))]
        self.assertEqual(labels, ["2026-03-01", "2026-03-02", "2026-03-05", "Total"])

    def test_running_timer_split(self):
        self.run_cli("start", "alpha", "--at", "2026-03-09 23:00")
        self.assertEqual(self.rows(self.report("--by", "day")),
                         [("2026-03-09", 60), ("2026-03-10", 720), ("Total", 780)])


class Range(Base):
    def setUp(self):
        super().setUp()
        self.add("alpha", "2026-03-01 09:00", "2026-03-01 11:00")
        self.add("beta", "2026-03-03 23:00", "2026-03-04 01:00", "--tag", "ops")
        self.add("alpha", "2026-03-05 10:00", "2026-03-05 10:45", "--tag", "ops")
        self.add("gamma", "2026-03-08 08:00", "2026-03-08 09:00")

    def test_inclusive_whole_days(self):
        self.assertEqual(self.rows(self.report("--from", "2026-03-01", "--to", "2026-03-05")),
                         [("alpha", 165), ("beta", 120), ("Total", 285)])

    def test_partial_entry_clipped_by_project(self):
        self.assertEqual(self.rows(self.report("--from", "2026-03-04", "--to", "2026-03-05")),
                         [("alpha", 45), ("beta", 60), ("Total", 105)])

    def test_partial_entry_clipped_by_day(self):
        self.assertEqual(self.rows(self.report("--by", "day", "--to", "2026-03-03")),
                         [("2026-03-01", 120), ("2026-03-03", 60), ("Total", 180)])

    def test_partial_entry_clipped_by_tag(self):
        self.assertEqual(self.rows(self.report("--by", "tag", "--from", "2026-03-04")),
                         [("(untagged)", 60), ("ops", 105), ("Total", 165)])

    def test_from_alone(self):
        self.assertEqual(self.rows(self.report("--from", "2026-03-05")),
                         [("alpha", 45), ("gamma", 60), ("Total", 105)])

    def test_to_alone(self):
        self.assertEqual(self.rows(self.report("--to", "2026-03-01")), [("alpha", 120), ("Total", 120)])

    def test_single_day(self):
        self.assertEqual(self.rows(self.report("--from", "2026-03-08", "--to", "2026-03-08")),
                         [("gamma", 60), ("Total", 60)])

    def test_rows_without_time_hidden(self):
        labels = [r[0] for r in self.rows(self.report("--from", "2026-03-06"))]
        self.assertEqual(labels, ["gamma", "Total"])

    def test_nothing_in_range(self):
        code, out, _ = self.run_cli("report", "--from", "2026-03-20")
        self.assertEqual((code, out.strip()), (0, "No entries."))

    def test_from_after_to(self):
        code, out, err = self.run_cli("report", "--from", "2026-03-05", "--to", "2026-03-01")
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())
        self.assertEqual(out.strip(), "")

    def test_unreadable_date(self):
        self.assertEqual(self.run_cli("report", "--from", "2026-02-30")[0], 2)
        self.assertEqual(self.run_cli("report", "--to", "march")[0], 2)

    def test_relative_dates(self):
        self.add("delta", "2026-03-09 10:00", "2026-03-09 10:20")
        self.assertEqual(self.rows(self.report("--from", "yesterday", "--to", "yesterday")),
                         [("delta", 20), ("Total", 20)])

    def test_combined_with_project_and_tag(self):
        self.assertEqual(self.rows(self.report("--project", "alpha", "--from", "2026-03-02")),
                         [("alpha", 45), ("Total", 45)])
        self.assertEqual(self.rows(self.report("--tag", "ops", "--to", "2026-03-03")),
                         [("beta", 60), ("Total", 60)])


class RunningAndTotals(Base):
    def test_running_timer_in_range(self):
        self.run_cli("start", "alpha", "--at", "2026-03-10 09:00")
        self.assertEqual(self.rows(self.report("--from", "today")), [("alpha", 180), ("Total", 180)])
        code, out, _ = self.run_cli("report", "--to", "yesterday")
        self.assertEqual(out.strip(), "No entries.")

    def test_total_equals_sum_of_rows(self):
        # 10m30s each: rows show 10m, so Total must be 20m (not 21m).
        self.add("alpha", "2026-03-01 09:00", "2026-03-01 09:10")
        self.add("beta", "2026-03-01 10:00", "2026-03-01 10:10")
        self.run_cli("edit", "1", "--end", "2026-03-01 09:10:30")
        self.run_cli("edit", "2", "--end", "2026-03-01 10:10:30")
        rows = self.rows(self.report())
        self.assertEqual(rows, [("alpha", 10), ("beta", 10), ("Total", 20)])

    def test_total_equals_sum_of_rows_by_day(self):
        # 23:58:30 -> 00:01:40 splits into 90s + 100s: rows show 1m each, Total 2m (not 3m).
        self.add("alpha", "2026-03-01 23:00", "2026-03-01 23:59")
        self.run_cli("edit", "1", "--start", "2026-03-01 23:58:30", "--end", "2026-03-02 00:01:40")
        rows = self.rows(self.report("--by", "day"))
        self.assertEqual(rows, [("2026-03-01", 1), ("2026-03-02", 1), ("Total", 2)])

    def test_unchanged_default_report(self):
        self.add("alpha", "2026-03-01 09:00", "2026-03-01 10:15")
        self.add("beta", "2026-03-01 11:00", "2026-03-01 11:45")
        self.assertEqual(self.rows(self.report()), [("alpha", 75), ("beta", 45), ("Total", 120)])


if __name__ == "__main__":
    unittest.main()
