"""Zero-model tests: every agent run uses tests/fake_agent.py."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import setup_bench as sb  # noqa: E402

FAKE_SRC = ROOT / "tests" / "fake_agent.py"
FAKE = "%s %s" % (sys.executable, FAKE_SRC)
FAKE_VARS = ("FAKE_SOLVE", "FAKE_CRASH", "FAKE_BLANK", "FAKE_DELEGATE", "FAKE_VERSION", "FAKE_MODEL_PLAIN", "FAKE_MODEL_SETUP", "FAKE_TASKS_DIR")


def run_cli(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = sb.main([str(a) for a in argv])
    return code, buf.getvalue()


def wrapper(path, code):
    """An agent command that runs `code`, then the fake agent."""
    Path(path).write_text("import os, sys, runpy\n%s\nrunpy.run_path(%r, run_name='__main__')\n" % (code, str(FAKE_SRC)))
    return "%s %s" % (sys.executable, path)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "out"
        self.cfg = self.tmp / "cfg"
        self.cfg.mkdir()
        # The benchmark strips variables that point into the checkout, so the fake
        # agent gets its reference solutions from a copy outside it.
        shutil.copytree(ROOT / "tasks", self.tmp / "tasks")
        os.environ["FAKE_TASKS_DIR"] = str(self.tmp / "tasks")

    def tearDown(self):
        shutil.rmtree(self.tmp)
        for k in FAKE_VARS:
            os.environ.pop(k, None)

    def bench(self, *extra, agent=FAKE, tasks="T1", runs="2"):
        return run_cli("run", "--agent", agent, "--tasks", tasks, "--runs", runs, "--out", self.out, *extra)


class Bench(Base):
    def test_setup_that_solves_wins_on_score(self):
        os.environ["FAKE_SOLVE"] = "setup"
        code, text = self.bench()
        self.assertEqual(code, 0)
        runs = sb.load_runs(self.out)
        self.assertEqual(len(runs), 4)
        for r in runs:
            want = 23 if r["arm"] == "setup" else 11  # reference vs untouched starter
            self.assertEqual((r["hidden"]["passed"], r["hidden"]["total"]), (want, 23), r)
            self.assertEqual(r["problems"], [])
        self.assertIn("valid runs: plain 2/2, setup 2/2", text)
        self.assertIn("score: setup better", text)
        self.assertIn("tokens: plain better (setup/plain = 3.0x;", text)
        self.assertIn("| setup | 23/23, 23/23 |", text)

    def test_equal_scores_are_no_detectable_difference(self):
        os.environ["FAKE_SOLVE"] = "plain,setup"
        code, text = self.bench()
        self.assertIn("score: no detectable difference (ranges overlap)", text)

    def test_hidden_tests_never_reach_the_agent(self):
        os.environ["FAKE_SOLVE"] = "setup"
        self.bench()
        for ws in (self.out / "workspaces").iterdir():
            names = {p.name for p in ws.rglob("*")}
            self.assertFalse(names & {"hidden", "_hidden_tests", "test_hidden_caret.py", "reference",
                                      "expected_tests.json"}, ws)

    def test_agent_env_does_not_point_at_checkout(self):
        seen = self.tmp / "env.json"
        agent = wrapper(self.tmp / "dump.py", "import json; json.dump(dict(os.environ, CWD=os.getcwd()), open(%r, 'w'))" % str(seen))
        os.environ["SB_TEST_POINTER"] = str(ROOT / "tasks")
        try:
            self.bench(agent=agent, runs="1")
        finally:
            os.environ.pop("SB_TEST_POINTER")
        env = json.loads(seen.read_text())
        self.assertNotIn("SB_TEST_POINTER", env)
        self.assertEqual(os.path.realpath(env["PWD"]), os.path.realpath(env["CWD"]))
        self.assertFalse(any(str(ROOT) in v or str(self.out) in v for v in env.values()), env)
        self.assertNotIn(str(self.out), env["CWD"])


class FailedRuns(Base):
    """Fix 1: a crashed, incomplete or usage-less run never helps an arm win."""

    def test_crashed_run_that_wrote_a_fix_cannot_win(self):
        os.environ["FAKE_SOLVE"] = "setup"
        os.environ["FAKE_CRASH"] = "setup"  # writes the solution, then dies with no result
        code, text = self.bench()
        self.assertIn("| setup ! | 23/23, 23/23 |", text)  # the policy: still graded and shown
        self.assertIn("valid runs: plain 2/2, setup 0/2", text)
        self.assertIn("no verdict: some planned runs are missing or failed", text)
        self.assertNotIn("better", text)
        # Fix 9: unknown spend is counted, never added in as zero.
        self.assertIn("tokens 2k (+2 run(s) unknown); cost $0.02 (+2 run(s) unknown); "
                      "agent time 2s (+2 run(s) unknown)", text)

    def test_missing_run_blocks_verdicts_and_totals(self):
        os.environ["FAKE_SOLVE"] = "setup"
        self.bench()
        (self.out / "runs" / "T1-plain-2.json").unlink()
        code, text = run_cli("report", self.out)
        self.assertIn("| plain ! | 11/23, missing |", text)
        self.assertIn("valid runs: plain 1/2, setup 2/2", text)
        self.assertIn("| plain ! | 11/23, incomplete |", text)
        self.assertNotIn("better", text)
        self.assertIn("Spent: 3 of 4 planned runs", text)

    def test_result_without_model_usage_is_unavailable_not_zero(self):
        agent = wrapper(self.tmp / "nousage.py",
                        "import builtins, json\n_p = builtins.print\n"
                        "def p(s, **k):\n    e = json.loads(s)\n    e.pop('modelUsage', None)\n    _p(json.dumps(e), **k)\n"
                        "builtins.print = p")
        code, text = self.bench(agent=agent, runs="1")
        r = sb.load_runs(self.out)[0]
        self.assertIsNone(r["tokens"])
        self.assertIn("usage unavailable", r["problems"])
        self.assertIn("| plain ! | 11/23 | ? |", text)
        self.assertIn("no verdict", text)

    def test_different_main_models_block_verdicts(self):
        os.environ["FAKE_SOLVE"] = "setup"
        os.environ["FAKE_MODEL_SETUP"] = "other-model"
        code, text = self.bench()
        self.assertIn("no verdict: compared runs did not all use one main model (fake-model, other-model)", text)

    def test_crossed_models_within_arms_block_verdicts(self):
        # Fix 4: plain A then B, setup B then A has the same model set per arm but no pairing.
        def run(model, passed):
            return {"problems": [], "main_model": model, "hidden": {"graded": True, "passed": passed, "total": 10},
                    "tokens": {"total": 1}, "duration_s": 1}
        out = sb.verdicts({"plain": [run("A", 10), run("B", 9)], "setup": [run("B", 2), run("A", 1)]}, 2)
        self.assertIn("no verdict: compared runs did not all use one main model (A, B)", out)

    def test_delegated_models_are_reported_separately(self):
        os.environ["FAKE_SOLVE"] = "setup"
        os.environ["FAKE_DELEGATE"] = "helper-model"
        code, text = self.bench()
        self.assertIn("Main model: plain fake-model; setup fake-model", text)
        self.assertIn("Delegated models: plain helper-model; setup helper-model", text)
        self.assertIn("score: setup better", text)

    def test_all_spend_unknown_says_unknown(self):
        code, text = self.bench(agent="false", runs="1")
        self.assertIn("tokens unknown; cost unknown; agent time unknown", text)


class Resume(Base):
    """Fix 2: records from a different experiment are never reused."""

    def test_rerun_resumes_without_repeating_runs(self):
        self.bench()
        code, text = self.bench()
        self.assertEqual(text.count("already done, skipping"), 4)

    def test_changed_model_is_refused_and_bench_json_kept(self):
        self.bench(runs="1")
        before = (self.out / "bench.json").read_text()
        with self.assertRaises(SystemExit) as cm:
            self.bench("--model", "haiku", runs="1")
        self.assertIn("different experiment", str(cm.exception))
        self.assertIn("model", str(cm.exception))
        self.assertEqual((self.out / "bench.json").read_text(), before)

    def test_changed_cli_version_or_task_is_refused(self):
        os.environ["FAKE_VERSION"] = "fake-agent 1.0"
        self.bench("--tasks-dir", self.tmp / "tasks", runs="1")
        os.environ["FAKE_VERSION"] = "fake-agent 2.0"
        with self.assertRaises(SystemExit) as cm:
            self.bench("--tasks-dir", self.tmp / "tasks", runs="1")
        self.assertIn("agent_version", str(cm.exception))
        os.environ["FAKE_VERSION"] = "fake-agent 1.0"
        with open(self.tmp / "tasks" / "T1" / "TASK.md", "a") as fh:
            fh.write("\nedited\n")
        with self.assertRaises(SystemExit) as cm:
            self.bench("--tasks-dir", self.tmp / "tasks", runs="1")
        self.assertIn("task_hashes", str(cm.exception))


    def test_orphan_records_without_bench_json_are_refused(self):
        self.bench(runs="1")
        (self.out / "bench.json").unlink()
        with self.assertRaises(SystemExit) as cm:
            self.bench(runs="1")
        self.assertIn("no bench.json", str(cm.exception))

    def test_changed_config_contents_are_refused(self):
        self.bench("--config-dir", self.cfg, runs="1")
        (self.cfg / "settings.json").write_text('{"effortLevel": "high"}')
        with self.assertRaises(SystemExit) as cm:
            self.bench("--config-dir", self.cfg, runs="1")
        self.assertIn("config_hash", str(cm.exception))

    def test_duplicate_task_ids_are_refused(self):
        # Fix 3: T1,T1 would count one record twice in the totals.
        with self.assertRaises(SystemExit) as cm:
            self.bench(tasks="T1,T1", runs="1")
        self.assertIn("listed twice", str(cm.exception))
        self.assertFalse(self.out.exists())

    def test_old_format_records_get_an_actionable_error(self):
        # Fix 2: records from before format 2 lack the fields verdicts need.
        self.bench(runs="1")
        for f in (self.out / "runs").glob("*.json"):
            r = json.loads(f.read_text())
            r.pop("format")
            f.write_text(json.dumps(r))
        with self.assertRaises(SystemExit) as cm:
            run_cli("report", self.out)
        self.assertIn("older setup-bench", str(cm.exception))
        self.assertIn("new --out", str(cm.exception))


class Grader(Base):
    """Fix 3: grading failures are told apart from failed tests."""

    def workspace(self, extra=None):
        ws = self.tmp / "ws"
        sb.make_workspace(ROOT / "tasks" / "T1", ws)
        shutil.copytree(ROOT / "tasks" / "T1" / "reference", ws, dirs_exist_ok=True)
        if extra:
            with open(ws / "semverlite" / "__init__.py", "a") as fh:
                fh.write("\n" + extra + "\n")
        return ws

    def test_stray_stdout_does_not_break_grading(self):
        ws = self.workspace("import atexit; atexit.register(lambda: print('@@ {not json'))\nprint('noise')")
        self.assertEqual(sb.score(ROOT / "tasks" / "T1", ws)["passed"], 23)

    def test_crashing_grader_is_a_grading_failure(self):
        ws = self.workspace("import os, unittest\n_r = unittest.TextTestRunner.run\n"
                            "unittest.TextTestRunner.run = lambda *a, **k: os._exit(3)")
        h = sb.score(ROOT / "tasks" / "T1", ws)
        self.assertFalse(h["graded"])
        self.assertIn("grader exited 3", h["error"])

    def test_broken_import_keeps_the_full_denominator(self):
        ws = self.workspace("raise ImportError('broken')")
        h = sb.score(ROOT / "tasks" / "T1", ws)
        self.assertEqual((h["graded"], h["passed"], h["total"]), (True, 0, 23))

    def test_missing_manifest_is_a_grading_failure(self):
        (self.tmp / "tasks" / "T1" / "expected_tests.json").unlink()
        h = sb.score(self.tmp / "tasks" / "T1", self.workspace())
        self.assertFalse(h["graded"])
        self.assertIn("no expected_tests.json", h["error"])

    def test_bad_manifest_stops_before_any_agent_call(self):
        # Fix 6: a duplicated id would turn 1 of 2 tests passing into 2/3.
        called = self.tmp / "called"
        agent = wrapper(self.tmp / "mark.py", "open(%r, 'w').close()" % str(called))
        m = self.tmp / "tasks" / "T1" / "expected_tests.json"
        ids = json.loads(m.read_text())["hidden"]
        for bad, why in (({"hidden": ids + ids[:1]}, "twice"), ({"hidden": [1, 2]}, "strings"),
                         ([], "strings"), ({"hidden": []}, "strings")):
            m.write_text(json.dumps(bad))
            with self.assertRaises(SystemExit) as cm:
                self.bench("--tasks-dir", self.tmp / "tasks", agent=agent, runs="1")
            self.assertIn(why, str(cm.exception))
        self.assertFalse(called.exists())

    def test_check_tasks(self):
        code, text = run_cli("check-tasks", "T1")
        self.assertEqual(code, 0, text)
        self.assertIn("starter 11/23, reference 23/23  OK", text)


class Canary(Base):
    """Fix 4: both arms must succeed, and both a project and a user-scope fact are probed."""

    def canary(self, agent=FAKE):
        return run_cli("canary", "--agent", agent, "--config-dir", self.cfg)

    def test_passes_with_isolating_agent_and_cleans_up(self):
        code, text = self.canary()
        self.assertEqual(code, 0, text)
        self.assertIn("PASS  setup arm knows the user codename (user rules)", text)
        self.assertIn("plain reply: Project: NONE. Personal: NONE.", text)
        self.assertIn("\nISOLATED", text)
        self.assertFalse((self.cfg / "rules").exists())

    def test_fails_when_plain_arm_leaks(self):
        agent = wrapper(self.tmp / "leaky.py", "sys.argv = [a for a in sys.argv if a != '--safe-mode']")
        code, text = self.canary(agent)
        self.assertEqual(code, 1)
        self.assertIn("FAIL  plain arm knows neither", text)

    def test_fails_when_plain_arm_crashes(self):
        os.environ["FAKE_CRASH"] = "plain"
        code, text = self.canary()
        self.assertEqual(code, 1)
        self.assertIn("FAIL  both arms returned a successful result", text)

    def test_cleanup_keeps_a_rule_created_during_the_probe(self):
        # Fix 1: the canary must never delete a real rule, even in a rules/ dir it created.
        agent = wrapper(self.tmp / "addrule.py",
                        "from pathlib import Path\n"
                        "p = Path(os.environ['CLAUDE_CONFIG_DIR'], 'rules', 'mine.md')\n"
                        "p.exists() or p.write_text('keep me')")
        code, text = self.canary(agent)
        self.assertEqual(code, 0, text)
        self.assertEqual(sorted(p.name for p in (self.cfg / "rules").iterdir()), ["mine.md"])

    def test_cleanup_keeps_existing_rules(self):
        (self.cfg / "rules").mkdir()
        (self.cfg / "rules" / "old.md").write_text("x")
        self.canary()
        self.assertEqual(sorted(p.name for p in (self.cfg / "rules").iterdir()), ["old.md"])

    def test_fails_on_blank_plain_reply(self):
        # Fix 7: a reply that names no codename is not the same as answering NONE.
        os.environ["FAKE_BLANK"] = "plain"
        code, text = self.canary()
        self.assertEqual(code, 1)
        self.assertIn("FAIL  plain arm answers NONE to both questions", text)

    def test_fails_when_user_scope_never_loads(self):
        agent = wrapper(self.tmp / "nouser.py", "os.environ.pop('CLAUDE_CONFIG_DIR', None)")
        code, text = self.canary(agent)
        self.assertEqual(code, 1)
        self.assertIn("FAIL  setup arm knows the user codename (user rules)", text)
        self.assertIn("PASS  setup arm knows the project codename (CLAUDE.md)", text)


class Pieces(unittest.TestCase):
    def test_verdict_needs_non_overlapping_ranges(self):
        self.assertIn("no detectable difference", sb.verdict([0.5, 1.0], [0.9, 1.0], "score", True))
        self.assertIn("setup better", sb.verdict([0.5, 0.6], [0.9, 1.0], "score", True))
        self.assertIn("plain better", sb.verdict([10, 12], [30, 31], "tokens", False))

    def test_plan_interleaves_arms(self):
        p = sb.plan(["T1", "T2"], 2)
        self.assertEqual(len(p), 8)
        self.assertEqual([a for t, a, r in p if t == "T1"], ["plain", "setup", "setup", "plain"])

    def test_arm_flags_differ_only_by_safe_mode(self):
        a = sb.agent_argv("claude", "plain", "x", "sonnet")
        b = sb.agent_argv("claude", "setup", "x", "sonnet")
        self.assertEqual([x for x in a if x != "--safe-mode"], b)

    def test_inherited_config_dir_inside_hidden_path_is_kept(self):
        # Fix 8: the path filter must not silently swap the setup for the default one.
        os.environ["CLAUDE_CONFIG_DIR"], old = str(ROOT / "my-config"), os.environ.get("CLAUDE_CONFIG_DIR")
        try:
            self.assertEqual(sb.agent_env(None, hide=[ROOT])["CLAUDE_CONFIG_DIR"], str(ROOT / "my-config"))
        finally:
            if old is None:
                os.environ.pop("CLAUDE_CONFIG_DIR")
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = old

    def test_parent_session_vars_are_dropped(self):
        os.environ["CLAUDECODE"] = "1"
        try:
            self.assertNotIn("CLAUDECODE", sb.agent_env(None))
        finally:
            os.environ.pop("CLAUDECODE")


if __name__ == "__main__":
    unittest.main()
