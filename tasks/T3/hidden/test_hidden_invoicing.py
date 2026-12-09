"""Hidden acceptance tests for T3 (invoicing). Every case follows TASK.md."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from tally.cli import main

ENTRY_V1 = {"id": 1, "project": "alpha", "start": "2026-03-02T09:00:00",
            "end": "2026-03-02T10:01:00", "note": "kickoff", "tags": []}


class Base(unittest.TestCase):
    now = "2026-04-01T12:00:00"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "t.json")
        self._env = {k: os.environ.get(k) for k in ("TALLY_FILE", "TALLY_NOW")}
        os.environ["TALLY_FILE"] = self.path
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

    def ok(self, *argv):
        code, out, err = self.run_cli(*argv)
        self.assertEqual(code, 0, "tally %s -> %s: %s" % (" ".join(argv), code, err))
        return out

    def data(self):
        with open(self.path) as fh:
            return json.load(fh)

    def invoice_json(self, *extra, project="alpha", frm="2026-03-01", to="2026-03-31"):
        out = self.ok("invoice", project, "--from", frm, "--to", to, "--format", "json", *extra)
        return json.loads(out)


class Rates(Base):
    def test_set_and_store_cents(self):
        self.ok("rate", "set", "alpha", "85.5")
        self.assertEqual(self.data()["projects"]["alpha"]["rate_cents"], 8550)
        self.assertEqual(self.ok("rate", "show", "alpha").strip(), "alpha 85.50")

    def test_no_float_error(self):
        self.ok("rate", "set", "alpha", "0.29")
        self.assertEqual(self.data()["projects"]["alpha"]["rate_cents"], 29)
        self.ok("rate", "set", "alpha", "19.99")
        self.assertEqual(self.data()["projects"]["alpha"]["rate_cents"], 1999)
        self.ok("rate", "set", "alpha", "85")
        self.assertEqual(self.data()["projects"]["alpha"]["rate_cents"], 8500)

    def test_bad_amounts_exit_2(self):
        for bad in ("0", "0.00", "85.505", "abc", "1e3", "-5"):
            code = self.run_cli("rate", "set", "alpha", bad)[0]
            self.assertEqual(code, 2, bad)

    def test_show_and_clear(self):
        self.ok("project", "add", "beta")
        self.assertEqual(self.ok("rate", "show", "beta").strip(), "beta (no rate)")
        self.ok("rate", "set", "beta", "100")
        self.ok("rate", "clear", "beta")
        self.assertEqual(self.ok("rate", "show", "beta").strip(), "beta (no rate)")
        self.assertIn(self.data()["projects"]["beta"].get("rate_cents"), (None,))


class Migration(Base):
    def write_v1(self):
        with open(self.path, "w") as fh:
            json.dump({"version": 1, "next_id": 2, "projects": {"alpha": {"archived": False}},
                       "entries": [ENTRY_V1]}, fh)

    def test_v1_loads_and_upgrades_on_save(self):
        self.write_v1()
        self.assertIn("alpha", self.ok("report"))
        self.ok("rate", "set", "alpha", "60")
        data = self.data()
        self.assertEqual(data["version"], 2)
        self.assertEqual(len(data["entries"]), 1)
        e = data["entries"][0]
        for key in ("id", "project", "start", "end", "note"):
            self.assertEqual(e[key], ENTRY_V1[key])
        self.assertEqual(data["projects"]["alpha"]["rate_cents"], 6000)

    def test_v1_invoice(self):
        self.write_v1()
        self.ok("rate", "set", "alpha", "60")
        inv = self.invoice_json()
        self.assertEqual(inv["total_minutes"], 66)
        self.assertEqual(inv["total_cents"], 6600)

    def test_newer_version_refused(self):
        with open(self.path, "w") as fh:
            json.dump({"version": 3, "entries": []}, fh)
        self.assertEqual(self.run_cli("report")[0], 1)
        self.assertEqual(self.run_cli("rate", "set", "alpha", "5")[0], 1)


class Rules(Base):
    def setUp(self):
        super().setUp()
        self.ok("rate", "set", "alpha", "85.50")
        self.ok("add", "alpha", "2026-03-02 09:00", "2026-03-02 10:01", "--note", "kickoff")  # 61m -> 66
        self.ok("add", "alpha", "2026-03-01 08:00", "2026-03-01 09:00")                      # 60m -> 60
        self.ok("add", "beta", "2026-03-02 11:00", "2026-03-02 12:00")                        # other project
        self.ok("add", "alpha", "2026-02-28 09:00", "2026-02-28 10:00")                      # before range
        self.ok("add", "alpha", "2026-03-31 23:30", "2026-04-01 00:30")                      # starts in range

    def test_json_shape_and_amounts(self):
        inv = self.invoice_json()
        self.assertEqual(inv["project"], "alpha")
        self.assertEqual((inv["from"], inv["to"]), ("2026-03-01", "2026-03-31"))
        self.assertEqual(inv["rate_cents"], 8550)
        self.assertIsNone(inv["invoice"])
        self.assertEqual([l["entry_id"] for l in inv["lines"]], [2, 1, 5])
        self.assertEqual([l["minutes"] for l in inv["lines"]], [60, 66, 60])
        self.assertEqual([l["amount_cents"] for l in inv["lines"]], [8550, 9405, 8550])
        self.assertEqual(inv["lines"][1]["date"], "2026-03-02")
        self.assertEqual(inv["lines"][1]["note"], "kickoff")
        self.assertEqual(inv["lines"][2]["date"], "2026-03-31")
        self.assertEqual(inv["total_minutes"], 186)
        self.assertEqual(inv["total_cents"], 26505)

    def test_running_timer_excluded(self):
        self.ok("start", "alpha", "--at", "2026-04-01 08:00")
        inv = self.invoice_json(to="2026-04-01")
        self.assertEqual(len(inv["lines"]), 3)

    def test_round_up_to_6_minutes(self):
        self.ok("rate", "set", "gamma", "60")
        self.ok("add", "gamma", "2026-03-10 09:00", "2026-03-10 09:01")
        self.ok("edit", "6", "--end", "2026-03-10 09:00:01")            # 1 second -> 6
        self.ok("add", "gamma", "2026-03-11 09:00", "2026-03-11 09:06")  # 6:00 -> 6
        self.ok("add", "gamma", "2026-03-12 09:00", "2026-03-12 09:07")
        self.ok("edit", "8", "--end", "2026-03-12 09:06:01")            # 6:01 -> 12
        inv = self.invoice_json(project="gamma")
        self.assertEqual([l["minutes"] for l in inv["lines"]], [6, 6, 12])
        self.assertEqual(inv["total_cents"], 600 + 600 + 1200)

    def test_half_up_rounding(self):
        self.ok("rate", "set", "delta", "25.05")
        self.ok("add", "delta", "2026-03-10 09:00", "2026-03-10 09:06")  # 2505 * 6 / 60 = 250.5
        inv = self.invoice_json(project="delta")
        self.assertEqual(inv["lines"][0]["amount_cents"], 251)
        self.ok("rate", "set", "eps", "33.33")
        self.ok("add", "eps", "2026-03-11 09:00", "2026-03-11 09:06")    # 333.3 -> 333
        self.assertEqual(self.invoice_json(project="eps")["total_cents"], 333)

    def test_csv(self):
        out = self.ok("invoice", "alpha", "--from", "2026-03-02", "--to", "2026-03-02", "--format", "csv")
        lines = out.strip().splitlines()
        self.assertEqual(lines[0], "entry_id,date,minutes,amount,note")
        self.assertEqual(lines[1], "1,2026-03-02,66,94.05,kickoff")
        self.assertEqual(lines[-1], "total,,66,94.05,")

    def test_text_has_total(self):
        out = self.ok("invoice", "alpha", "--from", "2026-03-01", "--to", "2026-03-31")
        self.assertIn("265.05", out)

    def test_without_mark_nothing_saved(self):
        before = self.data()
        self.invoice_json()
        self.assertEqual(self.data(), before)

    def test_mark_numbers_and_excludes(self):
        inv = self.invoice_json("--mark", frm="2026-03-01", to="2026-03-01")
        self.assertEqual(inv["invoice"], "INV-0001")
        entries = {e["id"]: e for e in self.data()["entries"]}
        self.assertEqual(entries[2].get("invoice"), "INV-0001")
        self.assertIn(entries[1].get("invoice"), (None,))
        inv2 = self.invoice_json("--mark")
        self.assertEqual(inv2["invoice"], "INV-0002")
        self.assertEqual([l["entry_id"] for l in inv2["lines"]], [1, 5])
        code, out, _ = self.run_cli("invoice", "alpha", "--from", "2026-03-01", "--to", "2026-03-31", "--mark")
        self.assertEqual((code, out.strip()), (0, "Nothing to invoice."))
        # Nothing-to-invoice did not consume a number.
        self.ok("add", "alpha", "2026-03-20 09:00", "2026-03-20 09:30")
        self.assertEqual(self.invoice_json("--mark")["invoice"], "INV-0003")

    def test_nothing_to_invoice_json(self):
        code, out, _ = self.run_cli("invoice", "alpha", "--from", "2026-01-01", "--to", "2026-01-31",
                                    "--format", "json")
        self.assertEqual((code, out.strip()), (0, "Nothing to invoice."))

    def test_invoiced_entries_locked(self):
        self.invoice_json("--mark", frm="2026-03-01", to="2026-03-01")
        code, _, err = self.run_cli("edit", "2", "--note", "changed")
        self.assertEqual(code, 1)
        self.assertTrue(err.strip())
        self.assertEqual(self.run_cli("rm", "2")[0], 1)
        self.ok("edit", "1", "--note", "still editable")

    def test_errors(self):
        code, _, err = self.run_cli("invoice", "beta", "--from", "2026-03-01", "--to", "2026-03-31")
        self.assertEqual(code, 1)
        self.assertIn("beta", err)
        code, _, err = self.run_cli("invoice", "nosuch", "--from", "2026-03-01", "--to", "2026-03-31")
        self.assertEqual(code, 1)
        self.assertIn("nosuch", err)
        self.assertEqual(self.run_cli("invoice", "alpha", "--from", "2026-03-31", "--to", "2026-03-01")[0], 2)

    def test_rate_cleared_is_error(self):
        self.ok("rate", "clear", "alpha")
        self.assertEqual(self.run_cli("invoice", "alpha", "--from", "2026-03-01", "--to", "2026-03-31")[0], 1)


class Docs(unittest.TestCase):
    def test_readme_section(self):
        here = os.getcwd()
        with open(os.path.join(here, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("## Invoicing", text)
        section = text.split("## Invoicing", 1)[1]
        for needle in ("rate set", "invoice", "--mark", "6"):
            self.assertIn(needle, section)
        self.assertRegex(section, r"(?i)version\s*2|v2")


if __name__ == "__main__":
    unittest.main()
