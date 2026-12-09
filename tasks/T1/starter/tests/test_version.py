import unittest

from semverlite import compare, parse_version
from semverlite.version import InvalidVersion


class ParseTests(unittest.TestCase):
    def test_parse_full(self):
        v = parse_version("1.2.3-rc.1+build.5")
        self.assertEqual(v.release, (1, 2, 3))
        self.assertEqual(v.prerelease, ("rc", 1))
        self.assertEqual(v.build, ("build", "5"))
        self.assertEqual(str(v), "1.2.3-rc.1+build.5")

    def test_leading_v(self):
        self.assertEqual(parse_version("v2.0.0"), parse_version("2.0.0"))

    def test_invalid(self):
        for bad in ("1.2", "01.2.3", "1.2.3-01", "1.2.3-", "a.b.c", ""):
            with self.assertRaises(InvalidVersion, msg=bad):
                parse_version(bad)


class OrderTests(unittest.TestCase):
    def test_spec_order(self):
        ordered = [
            "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
            "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0",
        ]
        parsed = [parse_version(v) for v in ordered]
        self.assertEqual(sorted(reversed(parsed)), parsed)

    def test_build_ignored(self):
        self.assertEqual(compare("1.0.0+a", "1.0.0+b"), 0)

    def test_compare(self):
        self.assertEqual(compare("1.2.3", "1.10.0"), -1)
        self.assertEqual(compare("2.0.0", "1.99.99"), 1)


if __name__ == "__main__":
    unittest.main()
