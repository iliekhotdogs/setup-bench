import unittest

from semverlite import max_satisfying, min_satisfying, parse_range, satisfies
from semverlite.ranges import InvalidRange


def desugar(text):
    return parse_range(text).desugar()


class DesugarTests(unittest.TestCase):
    def test_xranges(self):
        self.assertEqual(desugar("*"), ">=0.0.0")
        self.assertEqual(desugar("1.x"), ">=1.0.0 <2.0.0")
        self.assertEqual(desugar("1.2"), ">=1.2.0 <1.3.0")
        self.assertEqual(desugar(">1.2"), ">=1.3.0")
        self.assertEqual(desugar("<=1.2"), "<1.3.0")

    def test_tilde(self):
        self.assertEqual(desugar("~1.2.3"), ">=1.2.3 <1.3.0")
        self.assertEqual(desugar("~1.2"), ">=1.2.0 <1.3.0")
        self.assertEqual(desugar("~1"), ">=1.0.0 <2.0.0")
        self.assertEqual(desugar("~0.2.3"), ">=0.2.3 <0.3.0")

    def test_caret_major(self):
        self.assertEqual(desugar("^1.2.3"), ">=1.2.3 <2.0.0")
        self.assertEqual(desugar("^2.x"), ">=2.0.0 <3.0.0")

    def test_hyphen(self):
        self.assertEqual(desugar("1.2.3 - 2.3.4"), ">=1.2.3 <=2.3.4")
        self.assertEqual(desugar("1.2.3 - 2.3"), ">=1.2.3 <2.4.0")

    def test_union(self):
        self.assertEqual(desugar("1.x || >=2.5.0"), ">=1.0.0 <2.0.0 || >=2.5.0")

    def test_invalid(self):
        with self.assertRaises(InvalidRange):
            parse_range("~>>1")


class SatisfiesTests(unittest.TestCase):
    def test_basic(self):
        self.assertTrue(satisfies("1.4.0", "^1.2.3"))
        self.assertFalse(satisfies("2.0.0", "^1.2.3"))
        self.assertTrue(satisfies("1.2.9", "~1.2.3"))
        self.assertFalse(satisfies("1.3.0", "~1.2.3"))

    def test_prerelease_rule(self):
        self.assertTrue(satisfies("1.2.3-alpha.7", ">1.2.3-alpha.3"))
        self.assertFalse(satisfies("3.4.5-alpha.9", ">1.2.3-alpha.3"))
        self.assertFalse(satisfies("1.3.0-beta", "^1.2.3"))

    def test_invalid_version_is_false(self):
        self.assertFalse(satisfies("not.a.version", "*"))

    def test_max_min(self):
        versions = ["1.2.0", "1.2.9", "1.3.0", "2.0.0", "garbage"]
        self.assertEqual(str(max_satisfying(versions, "~1.2")), "1.2.9")
        self.assertEqual(str(min_satisfying(versions, "^1.2.0")), "1.2.0")
        self.assertIsNone(max_satisfying(versions, ">3"))


if __name__ == "__main__":
    unittest.main()
