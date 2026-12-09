import contextlib
import io
import unittest

from semverlite.cli import main


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_satisfies(self):
        self.assertEqual(run("satisfies", "1.4.0", "^1.2.3")[0], 0)
        self.assertEqual(run("satisfies", "2.4.0", "^1.2.3")[0], 1)

    def test_max_satisfying(self):
        code, out, _ = run("max-satisfying", "~1.2", "1.2.0", "1.2.9", "1.3.0")
        self.assertEqual((code, out.strip()), (0, "1.2.9"))

    def test_none(self):
        code, _, err = run("max-satisfying", ">5", "1.0.0")
        self.assertEqual(code, 1)
        self.assertIn("no version", err)

    def test_desugar(self):
        self.assertEqual(run("desugar", "~1.2.3")[1].strip(), ">=1.2.3 <1.3.0")

    def test_bad_range(self):
        self.assertEqual(run("desugar", "^^1")[0], 2)


if __name__ == "__main__":
    unittest.main()
