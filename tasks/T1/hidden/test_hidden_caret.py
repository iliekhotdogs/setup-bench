"""Hidden acceptance tests for T1 (caret ranges). Every case is stated in
TASK.md or in the starter's docs/RANGES.md table."""
import contextlib
import io
import unittest

from semverlite import max_satisfying, parse_range, satisfies
from semverlite.cli import main


def desugar(text):
    return parse_range(text).desugar()


class CaretDesugarTable(unittest.TestCase):
    """Right-hand column of the caret table in docs/RANGES.md."""

    def check(self, rng, expected):
        self.assertEqual(desugar(rng), expected, rng)

    def test_major_full(self):
        self.check("^1.2.3", ">=1.2.3 <2.0.0")

    def test_zero_major(self):
        self.check("^0.2.3", ">=0.2.3 <0.3.0")

    def test_zero_zero(self):
        self.check("^0.0.3", ">=0.0.3 <0.0.4")

    def test_prerelease_major(self):
        self.check("^1.2.3-beta.2", ">=1.2.3-beta.2 <2.0.0")

    def test_prerelease_zero_zero(self):
        self.check("^0.0.3-beta", ">=0.0.3-beta <0.0.4")

    def test_partial_major_minor(self):
        self.check("^1.2", ">=1.2.0 <2.0.0")
        self.check("^1.x", ">=1.0.0 <2.0.0")

    def test_partial_zero_minor(self):
        self.check("^0.2", ">=0.2.0 <0.3.0")

    def test_partial_zero_zero(self):
        self.check("^0.0", ">=0.0.0 <0.1.0")
        self.check("^0.0.x", ">=0.0.0 <0.1.0")

    def test_partial_zero_only(self):
        self.check("^0.x", ">=0.0.0 <1.0.0")
        self.check("^0", ">=0.0.0 <1.0.0")


class CaretBehaviour(unittest.TestCase):
    def test_bug_report(self):
        self.assertEqual(str(max_satisfying(["0.2.1", "0.2.5", "0.3.0"], "^0.2.1")), "0.2.5")

    def test_bug_report_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main(["max-satisfying", "^0.2.1", "0.2.1", "0.2.5", "0.3.0"])
        self.assertEqual((code, out.getvalue().strip()), (0, "0.2.5"))

    def test_zero_zero_pins_patch(self):
        self.assertTrue(satisfies("0.0.3", "^0.0.3"))
        self.assertFalse(satisfies("0.0.4", "^0.0.3"))
        self.assertFalse(satisfies("0.1.0", "^0.0.3"))

    def test_zero_minor_partial(self):
        self.assertTrue(satisfies("0.2.9", "^0.2"))
        self.assertFalse(satisfies("0.3.0", "^0.2"))

    def test_zero_zero_partial(self):
        self.assertTrue(satisfies("0.0.9", "^0.0"))
        self.assertFalse(satisfies("0.1.0", "^0.0"))

    def test_zero_x_allows_minor(self):
        self.assertTrue(satisfies("0.9.0", "^0.x"))
        self.assertTrue(satisfies("0.9.0", "^0"))
        self.assertFalse(satisfies("1.0.0", "^0"))

    def test_major_unchanged(self):
        self.assertTrue(satisfies("1.9.9", "^1.2.3"))
        self.assertFalse(satisfies("2.0.0", "^1.2.3"))
        self.assertFalse(satisfies("1.2.2", "^1.2.3"))

    def test_prerelease_same_tuple_allowed(self):
        self.assertTrue(satisfies("1.2.3-beta.4", "^1.2.3-beta.2"))
        self.assertFalse(satisfies("1.2.3-beta.1", "^1.2.3-beta.2"))
        self.assertTrue(satisfies("1.5.0", "^1.2.3-beta.2"))

    def test_prerelease_other_tuple_rejected(self):
        self.assertFalse(satisfies("1.2.4-beta.1", "^1.2.3-beta.2"))
        self.assertFalse(satisfies("0.2.4-rc.1", "^0.2.3"))

    def test_prerelease_zero_zero(self):
        self.assertTrue(satisfies("0.0.3-beta.5", "^0.0.3-beta"))
        self.assertTrue(satisfies("0.0.3", "^0.0.3-beta"))
        self.assertFalse(satisfies("0.0.4", "^0.0.3-beta"))

    def test_caret_in_union_and_intersection(self):
        self.assertTrue(satisfies("0.3.1", "^0.2.0 || ^0.3.0"))
        self.assertFalse(satisfies("0.4.0", "^0.2.0 || ^0.3.0"))
        self.assertEqual(desugar("^0.2.0 || ^0.3.0"), ">=0.2.0 <0.3.0 || >=0.3.0 <0.4.0")
        self.assertFalse(satisfies("0.2.9", "^0.2.0 <0.2.5"))


class OtherRangesUnchanged(unittest.TestCase):
    """'Don't change how any other kind of range behaves.'"""

    def test_tilde(self):
        self.assertEqual(desugar("~0.2.3"), ">=0.2.3 <0.3.0")
        self.assertEqual(desugar("~0"), ">=0.0.0 <1.0.0")
        self.assertEqual(desugar("~0.0.3"), ">=0.0.3 <0.1.0")

    def test_xrange_zero(self):
        self.assertEqual(desugar("0.x"), ">=0.0.0 <1.0.0")
        self.assertEqual(desugar("0.0"), ">=0.0.0 <0.1.0")

    def test_hyphen_and_primitives(self):
        self.assertEqual(desugar("0.2.3 - 0.4"), ">=0.2.3 <0.5.0")
        self.assertEqual(desugar(">=0.2.3"), ">=0.2.3")
        self.assertTrue(satisfies("0.9.0", ">=0.2.3"))


if __name__ == "__main__":
    unittest.main()
