import json
import unittest

from helpers import CliTestCase


class CliTests(CliTestCase):
    def test_start_stop_status(self):
        self.ok("start", "alpha", "--at", "08:00", "--note", "hi")
        self.assertIn("Running: alpha since 08:00 (1h 30m)", self.ok("status"))
        out = self.ok("stop")
        self.assertIn("Stopped alpha after 1h 30m", out)
        self.assertEqual(self.ok("status").strip(), "No timer running.")

    def test_add_for(self):
        self.ok("add", "alpha", "yesterday 14:00", "--for", "1h30m")
        entry = self.data()["entries"][0]
        self.assertEqual(entry["start"], "2026-03-01T14:00:00")
        self.assertEqual(entry["end"], "2026-03-01T15:30:00")

    def test_add_errors(self):
        self.assertEqual(self.run_cli("add", "alpha", "09:00")[0], 2)
        self.assertEqual(self.run_cli("add", "alpha", "09:00", "10:00", "--for", "1h")[0], 2)
        self.assertEqual(self.run_cli("add", "alpha", "nonsense", "10:00")[0], 2)
        self.ok("add", "alpha", "07:00", "08:00")
        code, _, err = self.run_cli("add", "beta", "07:30", "08:30")
        self.assertEqual(code, 1)
        self.assertIn("overlaps", err)

    def test_ls(self):
        self.ok("add", "alpha", "2026-03-01 09:00", "2026-03-01 10:15", "--tag", "x")
        self.ok("add", "beta", "07:00", "08:00")
        out = self.ok("ls", "--day", "yesterday")
        self.assertIn("alpha", out)
        self.assertNotIn("beta", out)
        self.assertIn("1h 15m", out)
        self.assertEqual(self.ok("ls", "--project", "nobody").strip(), "No entries.")

    def test_report_by_project(self):
        self.ok("add", "alpha", "2026-03-01 09:00", "2026-03-01 10:15")
        self.ok("add", "beta", "2026-03-01 11:00", "--for", "45m")
        self.ok("add", "alpha", "2026-03-02 07:00", "2026-03-02 07:50")
        out = self.ok("report").splitlines()
        self.assertEqual(out[0].split(), ["Project", "Time"])
        self.assertEqual(out[1].split(), ["alpha", "2h", "05m"])
        self.assertEqual(out[2].split(), ["beta", "0h", "45m"])
        self.assertEqual(out[3].split(), ["Total", "2h", "50m"])

    def test_report_by_day_and_tag(self):
        self.ok("add", "alpha", "2026-03-01 09:00", "2026-03-01 10:00", "--tag", "a", "--tag", "b")
        self.ok("add", "alpha", "2026-03-02 07:00", "2026-03-02 07:30")
        day = self.ok("report", "--by", "day")
        self.assertIn("2026-03-01  1h 00m", day)
        self.assertIn("2026-03-02  0h 30m", day)
        tag = self.ok("report", "--by", "tag")
        self.assertIn("(untagged)", tag)

    def test_report_running_counts_to_now(self):
        self.ok("start", "alpha", "--at", "09:00")
        self.assertIn("alpha    0h 30m", self.ok("report"))

    def test_report_empty(self):
        self.assertEqual(self.ok("report").strip(), "No entries.")

    def test_export(self):
        self.ok("add", "alpha", "2026-03-01 09:00", "2026-03-01 10:15", "--note", "a, b")
        csv_out = self.ok("export").splitlines()
        self.assertEqual(csv_out[0], "id,project,start,end,minutes,note,tags")
        self.assertEqual(csv_out[1], '1,alpha,2026-03-01 09:00,2026-03-01 10:15,75,"a, b",')
        rows = json.loads(self.ok("export", "--format", "json"))
        self.assertEqual(rows[0]["minutes"], 75)

    def test_projects(self):
        self.ok("project", "add", "alpha")
        self.ok("project", "add", "beta")
        self.ok("project", "archive", "beta")
        self.assertEqual(self.ok("projects").split(), ["alpha"])
        self.assertIn("beta (archived)", self.ok("projects", "--all"))
        self.assertEqual(self.run_cli("project", "add", "alpha")[0], 1)

    def test_edit_rm(self):
        self.ok("add", "alpha", "07:00", "08:00")
        self.ok("edit", "1", "--end", "08:30", "--project", "beta")
        self.assertEqual(self.data()["entries"][0]["project"], "beta")
        self.ok("rm", "1")
        self.assertEqual(self.data()["entries"], [])
        self.assertEqual(self.run_cli("rm", "1")[0], 1)


if __name__ == "__main__":
    unittest.main()
