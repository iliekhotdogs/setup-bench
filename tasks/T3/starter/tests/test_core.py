import os
import tempfile
import unittest
from datetime import datetime

from tally.core import Tracker, TrackerError
from tally.store import Store, StoreError


def dt(day, hm):
    h, m = hm.split(":")
    return datetime(2026, 3, day, int(h), int(m))


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.t = Tracker(Store(os.path.join(tempfile.mkdtemp(), "t.json")))

    def test_start_stop(self):
        e = self.t.start("Alpha", dt(1, "09:00"), tags=["#Design", "design"])
        self.assertEqual(e.project, "alpha")
        self.assertEqual(e.tags, ["design"])
        self.assertIs(self.t.running(), e)
        self.t.stop(dt(1, "10:00"))
        self.assertIsNone(self.t.running())
        self.assertEqual(e.seconds(dt(9, "00:00")), 3600)

    def test_single_running_timer(self):
        self.t.start("alpha", dt(1, "09:00"))
        with self.assertRaises(TrackerError):
            self.t.start("beta", dt(1, "09:30"))

    def test_stop_before_start(self):
        self.t.start("alpha", dt(1, "09:00"))
        with self.assertRaises(TrackerError):
            self.t.stop(dt(1, "08:00"))

    def test_overlap(self):
        self.t.add("alpha", dt(1, "09:00"), dt(1, "10:00"))
        with self.assertRaises(TrackerError):
            self.t.add("beta", dt(1, "09:30"), dt(1, "11:00"))
        self.t.add("beta", dt(1, "10:00"), dt(1, "11:00"))  # touching is fine

    def test_running_entry_blocks_later_entries(self):
        self.t.start("alpha", dt(1, "09:00"))
        with self.assertRaises(TrackerError):
            self.t.add("beta", dt(1, "12:00"), dt(1, "13:00"))

    def test_edit(self):
        e = self.t.add("alpha", dt(1, "09:00"), dt(1, "10:00"))
        self.t.edit(e.id, end=dt(1, "10:30"), note=" fixed ")
        self.assertEqual(e.end, dt(1, "10:30"))
        self.assertEqual(e.note, "fixed")
        with self.assertRaises(TrackerError):
            self.t.edit(e.id, end=dt(1, "08:00"))

    def test_archive(self):
        self.t.add("alpha", dt(1, "09:00"), dt(1, "10:00"))
        self.t.set_archived("alpha", True)
        with self.assertRaises(TrackerError):
            self.t.start("alpha", dt(1, "11:00"))
        self.assertEqual(self.t.list_projects(), [])
        self.assertEqual(len(self.t.list_projects(include_archived=True)), 1)

    def test_bad_name(self):
        with self.assertRaises(TrackerError):
            self.t.add_project("has space")

    def test_entries_filter(self):
        self.t.add("alpha", dt(2, "09:00"), dt(2, "10:00"), tags=["x"])
        self.t.add("beta", dt(1, "09:00"), dt(1, "10:00"))
        self.assertEqual([e.project for e in self.t.entries()], ["beta", "alpha"])
        self.assertEqual([e.project for e in self.t.entries(tag="#x")], ["alpha"])
        self.assertEqual([e.project for e in self.t.entries(on=dt(1, "00:00").date())], ["beta"])


class StoreTests(unittest.TestCase):
    def test_roundtrip(self):
        path = os.path.join(tempfile.mkdtemp(), "s.json")
        s = Store(path)
        t = Tracker(s)
        t.add("alpha", dt(1, "09:00"), dt(1, "10:00"), note="n", tags=["a"])
        t.start("beta", dt(1, "11:00"))
        s.save()
        s2 = Store(path).load()
        self.assertEqual([e.to_dict() for e in s2.entries], [e.to_dict() for e in s.entries])
        self.assertEqual(s2.next_id, 3)

    def test_bad_version(self):
        path = os.path.join(tempfile.mkdtemp(), "s.json")
        with open(path, "w") as fh:
            fh.write('{"version": 99}')
        with self.assertRaises(StoreError):
            Store(path).load()

    def test_missing_file_is_empty(self):
        s = Store(os.path.join(tempfile.mkdtemp(), "nope.json")).load()
        self.assertEqual(s.entries, [])


if __name__ == "__main__":
    unittest.main()
