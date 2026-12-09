import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from tally.cli import main


class CliTestCase(unittest.TestCase):
    """Runs the CLI against a temporary data file with a frozen clock."""

    now = "2026-03-02T09:30:00"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "tally.json")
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

    def set_now(self, value):
        os.environ["TALLY_NOW"] = value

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
        self.assertEqual(code, 0, "tally %s failed: %s" % (" ".join(argv), err))
        return out

    def data(self):
        with open(self.path) as fh:
            return json.load(fh)
