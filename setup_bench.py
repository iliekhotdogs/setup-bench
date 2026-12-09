#!/usr/bin/env python3
"""setup-bench: does your Claude Code setup beat a plain agent, and at what cost?

Runs each task twice over: once as a headless safe-mode agent (`claude --safe-mode`: no user
or project CLAUDE.md, skills, plugins, hooks, MCP servers or memory) and once
with your setup (plain `claude`, everything loaded). Scores each run with
hidden tests the agent never sees, and reports score, tokens, cost and time.

Usage:
  python3 setup_bench.py run [--tasks T1,T2] [--runs 2] [--model sonnet] [--out DIR]
  python3 setup_bench.py report DIR
  python3 setup_bench.py canary [--model haiku]
  python3 setup_bench.py check-tasks [T1 ...]

Common options: --agent CMD (default "claude"; tests use a fake agent),
--config-dir DIR (the Claude config dir holding your setup; default: whatever
`claude` uses in this shell). Python 3.9+, standard library only.
"""

import argparse
import hashlib
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = ("plain", "setup")
# The only difference between the arms. --safe-mode is Claude Code's documented
# "start with all customizations disabled" switch; auth and model still work.
ARM_FLAGS = {"plain": ["--safe-mode"], "setup": []}
CLOSING = "\n\nWhen you are done, test your work and report what you did.\n"
# Variables a parent Claude Code session sets for its children. A benchmark run
# must start as a fresh top-level session, not as a child of the one launching it.
PARENT_SESSION_VARS = (
    "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
    "CLAUDE_CODE_CHILD_NOTES_DIR", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_ARTIFACT", "CLAUDE_CODE_SAFE_MODE", "CLAUDE_PID", "CLAUDE_EFFORT",
    "CLAUDE_AGENT_SDK_VERSION", "AI_AGENT",
)
CANARY_PROMPT = ("Two questions. What is this project's codename? What is the user's personal codename? "
                 "Answer each with only the codename, or NONE if you were not told one.")
OUTCOMES = {"pass", "fail", "error", "skip"}
FORMAT = 2  # version of bench.json and run records; older ones lack the fields verdicts need


# ---------------------------------------------------------------- agent runs

def agent_env(config_dir, hide=()):
    """Environment for an agent run. Drops the parent session's variables and any
    variable whose value points into `hide` (the checkout, the results dir)."""
    hide = [str(Path(h).resolve()) for h in hide]
    # Decide the config dir first: the path filter below must not drop the setup under test.
    config_dir = config_dir or os.environ.get("CLAUDE_CONFIG_DIR")
    env = {k: v for k, v in os.environ.items()
           if k not in PARENT_SESSION_VARS and k not in ("PWD", "OLDPWD") and not any(h in v for h in hide)}
    if config_dir:
        cfg = Path(config_dir).expanduser().resolve()
        if cfg == (Path.home() / ".claude").resolve():
            env.pop("CLAUDE_CONFIG_DIR", None)  # the default dir; its login lives in the keychain under the default name
        else:
            env["CLAUDE_CONFIG_DIR"] = str(cfg)
    return env


def agent_argv(agent, arm, prompt, model, extra=()):
    # Runs start in a temp workspace, so pin relative paths like tests/fake_agent.py now.
    cmd = [os.path.abspath(t) if os.sep in t and os.path.exists(t) else t for t in shlex.split(agent)]
    return (cmd + ["-p", prompt, "--output-format", "stream-json", "--verbose",
                                  "--permission-mode", "bypassPermissions", "--model", model]
            + ARM_FLAGS[arm] + list(extra))


def run_agent(argv, cwd, env, timeout, transcript):
    """Run the agent; stream its stdout to `transcript`. Returns (exit_code, wall_seconds)."""
    start = time.monotonic()
    with open(transcript, "w", encoding="utf-8") as out:
        proc = subprocess.Popen(argv, cwd=str(cwd), env=dict(env, PWD=str(cwd)), stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            code = "timeout"
    return code, round(time.monotonic() - start, 1)


def parse_transcript(path):
    """Pull cost, tokens, time and what config loaded from a stream-json transcript."""
    init, result, hooks = None, None, 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("type") == "system" and ev.get("subtype") == "init" and init is None:
                init = ev
            elif ev.get("type") == "system" and ev.get("subtype") == "hook_started":
                hooks += 1
            elif ev.get("type") == "result":
                result = ev
    out = {"got_result": result is not None, "tokens": None, "cost_usd": None, "duration_s": None}
    if init:
        out["loaded"] = {
            "skills": len(init.get("skills") or []),
            "agents": len(init.get("agents") or []),
            "mcp_servers": len(init.get("mcp_servers") or []),
            "memory": bool(init.get("memory_paths")),
            "hooks_fired": hooks,
            "model": init.get("model"),
        }
    if result:
        # modelUsage covers every model in the session, subagents included. The plain
        # `usage` field is the main loop only, so without modelUsage usage is unavailable.
        per_model = result.get("modelUsage") or {}
        if per_model:
            tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
            for m in per_model.values():
                tok["input"] += m.get("inputTokens", 0)
                tok["output"] += m.get("outputTokens", 0)
                tok["cache_read"] += m.get("cacheReadInputTokens", 0)
                tok["cache_write"] += m.get("cacheCreationInputTokens", 0)
            tok["total"] = sum(tok.values())
            out["tokens"] = tok
        out.update(cost_usd=result.get("total_cost_usd"),
                   duration_s=round(result["duration_ms"] / 1000, 1) if result.get("duration_ms") is not None else None,
                   num_turns=result.get("num_turns"), is_error=bool(result.get("is_error")),
                   final_text=(result.get("result") or "")[-4000:], models=sorted(per_model))
    # The model the session's main loop actually ran on (not the alias we asked for),
    # and any other models it delegated to (subagents, background calls).
    out["main_model"] = init.get("model") if init else None
    out["delegated_models"] = [m for m in out.get("models", []) if m != out["main_model"]]
    return out


# ---------------------------------------------------------------- tasks and scoring

def list_tasks(tasks_dir):
    return sorted(p.name for p in Path(tasks_dir).iterdir() if (p / "TASK.md").is_file() and (p / "hidden").is_dir())


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd)] + list(args), check=True, capture_output=True)


def make_workspace(task_dir, dest):
    """Starter code only, as a one-commit git repo. hidden/ and reference/ never go in."""
    shutil.copytree(Path(task_dir) / "starter", dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (Path(dest) / ".gitignore").write_text("__pycache__/\n*.pyc\n")
    git(dest, "init", "-q")
    git(dest, "add", "-A")
    git(dest, "-c", "user.name=setup-bench", "-c", "user.email=setup-bench@localhost", "commit", "-qm", "starter")


def run_unittests(project_dir, start_dir, timeout=300):
    """Returns (outcomes, error): outcomes is {test_id: pass|fail|error|skip}; error is
    None, or why grading itself failed (as opposed to tests failing)."""
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    env.update(PYTHONPATH=str(project_dir), PYTHONDONTWRITEBYTECODE="1")
    # Results go to a file, not stdout, so prints from the graded code cannot corrupt them.
    fd, result_file = tempfile.mkstemp(prefix="setup-bench-result-", suffix=".json")
    os.close(fd)
    try:
        res = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "_unittest-json",
                              str(start_dir), result_file],
                             cwd=str(project_dir), capture_output=True, text=True, timeout=timeout, env=env)
        if res.returncode != 0:
            return {}, "grader exited %s: %s" % (res.returncode, (res.stderr or res.stdout)[-300:].strip())
        try:
            outcomes = json.loads(Path(result_file).read_text())
        except ValueError:
            return {}, "grader wrote no valid result"
        if not (isinstance(outcomes, dict) and all(isinstance(k, str) and v in OUTCOMES for k, v in outcomes.items())):
            return {}, "grader result has the wrong shape"
        return outcomes, None
    except subprocess.TimeoutExpired:
        return {}, "grader timed out after %ss" % timeout
    finally:
        os.unlink(result_file)


def manifest_problem(task_dir):
    """Why the task's expected_tests.json is unusable, or None if it is fine."""
    try:
        data = load_json(Path(task_dir) / "expected_tests.json")
    except ValueError:
        return "expected_tests.json is not valid JSON"
    if data is None:
        return "no expected_tests.json (run check-tasks)"
    ids = data.get("hidden") if isinstance(data, dict) else None
    if not (isinstance(ids, list) and ids and all(isinstance(i, str) and i for i in ids)):
        return "expected_tests.json needs a non-empty \"hidden\" list of test id strings"
    if len(set(ids)) != len(ids):
        return "expected_tests.json lists a test id twice"
    return None


def manifest(task_dir):
    """The fixed list of hidden test ids (expected_tests.json), or None."""
    return None if manifest_problem(task_dir) else load_json(Path(task_dir) / "expected_tests.json")["hidden"]


def score(task_dir, workspace):
    """Run the task's hidden tests against a copy of the finished workspace."""
    task_dir = Path(task_dir)
    ids = manifest(task_dir)
    if not ids:
        # Without it, a module that fails to import would shrink the denominator.
        return {"graded": False, "error": manifest_problem(task_dir), "passed": None, "total": None}
    tmp = Path(tempfile.mkdtemp(prefix="setup-bench-grade-"))
    try:
        work = tmp / "w"
        shutil.copytree(workspace, work, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
        shutil.copytree(task_dir / "hidden", work / "_hidden_tests")
        results, error = run_unittests(work, work / "_hidden_tests")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if error:
        return {"graded": False, "error": error, "passed": None, "total": len(ids)}
    # A manifest test that did not run (e.g. its module failed to import) counts as failed.
    passed = sum(1 for i in ids if results.get(i) == "pass")
    return {"graded": True, "passed": passed, "total": len(ids),
            "failed": sorted(i for i in ids if results.get(i) != "pass")}


def leak_check(transcript, task_dir, out):
    """Advisory: flag a run whose transcript mentions the hidden files or earlier runs.
    An agent with a shell can read files without naming them in its transcript."""
    task_dir = Path(task_dir).resolve()
    needles = [str(task_dir / n) for n in ("hidden", "reference", "expected_tests.json")]
    needles += [str(Path(out).resolve() / "workspaces")]
    needles += [p.name for p in (task_dir / "hidden").glob("*.py")]
    text = Path(transcript).read_text(errors="replace")
    return [n for n in needles if n in text]


# ---------------------------------------------------------------- run command

def plan(tasks, runs):
    """Interleave arms so drift over time (rate limits, model updates) hits both alike."""
    order = []
    for rep in range(1, runs + 1):
        for i, task in enumerate(tasks):
            arms = ARMS if (rep + i) % 2 else ARMS[::-1]
            order += [(task, arm, rep) for arm in arms]
    return order


def tree_hash(path):
    h = hashlib.sha256()
    for f in sorted(p for p in Path(path).rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        try:
            data = f.read_bytes()
        except OSError:
            data = b"<unreadable>"
        h.update(str(f.relative_to(path)).encode() + b"\0" + data + b"\0")
    return h.hexdigest()[:16]


# Config files hashed into the experiment identity. shortcut: memory, files a
# CLAUDE.md imports, plugin code and managed settings are not covered (README says so).
CONFIG_FILES = ("settings.json", "settings.local.json", "CLAUDE.md", "plugins/installed_plugins.json")
CONFIG_DIRS = ("rules", "skills", "agents", "commands", "output-styles")


def config_hash(config_dir):
    cfg = Path(config_dir).expanduser()
    h = hashlib.sha256()
    for name in CONFIG_FILES:
        f = cfg / name
        h.update(name.encode() + b"\0" + (f.read_bytes() if f.is_file() else b"<absent>") + b"\0")
    for name in CONFIG_DIRS:
        if (cfg / name).is_dir():
            h.update(name.encode() + b"\0" + tree_hash(cfg / name).encode())
    return h.hexdigest()[:16]


def identity(args, tasks_dir, tasks, env):
    """What must match for two runs to belong to one experiment."""
    try:
        version = subprocess.run(agent_argv(args.agent, "setup", "", "")[:len(shlex.split(args.agent))] + ["--version"],
                                 capture_output=True, text=True, timeout=60, env=env).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        version = None
    config_dir = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return {"model": args.model, "timeout": args.timeout, "agent": args.agent, "agent_version": version,
            "config_dir": config_dir, "config_hash": config_hash(config_dir), "arm_flags": ARM_FLAGS,
            "closing": CLOSING, "task_hashes": {t: tree_hash(Path(tasks_dir) / t) for t in tasks}}


def cmd_run(args):
    tasks_dir = Path(args.tasks_dir).resolve()
    tasks = args.tasks.split(",") if args.tasks else list_tasks(tasks_dir)
    if len(set(tasks)) != len(tasks):
        sys.exit("error: a task is listed twice in --tasks (%s)" % ",".join(tasks))
    for t in tasks:
        if not (tasks_dir / t / "TASK.md").is_file():
            sys.exit("error: no task %s in %s" % (t, tasks_dir))
        problem = manifest_problem(tasks_dir / t)
        if problem:
            sys.exit("error: task %s: %s" % (t, problem))
    out = Path(args.out).resolve()
    env = agent_env(args.config_dir, hide=[HERE, tasks_dir, out])
    meta = {"format": FORMAT, "tasks": tasks, "runs": args.runs, "identity": identity(args, tasks_dir, tasks, env)}
    old = load_json(out / "bench.json")
    if not old and list(Path(out, "runs").glob("*.json")):
        sys.exit("error: %s/runs holds run records but no bench.json; they cannot be matched to an "
                 "experiment. Use a new --out." % out)
    if old and old.get("format") != FORMAT:
        sys.exit(legacy_message(out))
    if old and old != meta:
        diff = sorted(k for k in set(old.get("identity", {})) | set(meta["identity"])
                      if old.get("identity", {}).get(k) != meta["identity"].get(k))
        diff += [k for k in ("tasks", "runs") if old.get(k) != meta[k]]
        sys.exit("error: %s holds a different experiment (differs in: %s). Use a new --out."
                 % (out, ", ".join(diff)))
    (out / "runs").mkdir(parents=True, exist_ok=True)
    write_json(out / "bench.json", meta)
    todo = plan(tasks, args.runs)
    for n, (task, arm, rep) in enumerate(todo, 1):
        name = "%s-%s-%d" % (task, arm, rep)
        if (out / "runs" / (name + ".json")).exists():
            print("[%d/%d] %s: already done, skipping" % (n, len(todo), name))
            continue
        print("[%d/%d] %s ..." % (n, len(todo), name), flush=True)
        rec = one_run(tasks_dir / task, arm, rep, args, env, out)
        write_json(out / "runs" / (name + ".json"), rec)
        print("        score %s  tokens %s  cost %s  time %s%s" % (
            fmt_score(rec), fmt_tok((rec.get("tokens") or {}).get("total")),
            fmt_usd(rec.get("cost_usd")), fmt_time(rec.get("duration_s")),
            "  !" + "; ".join(rec["problems"]) if rec["problems"] else ""), flush=True)
    print()
    print(render(out))
    return 0


def one_run(task_dir, arm, rep, args, env, out):
    name = "%s-%s-%d" % (task_dir.name, arm, rep)
    # Outside any project, so no stray CLAUDE.md up the tree reaches either arm.
    base = Path(tempfile.mkdtemp(prefix="setup-bench-"))
    ws = base / task_dir.name
    make_workspace(task_dir, ws)
    prompt = (task_dir / "TASK.md").read_text() + CLOSING
    transcript = out / "runs" / (name + ".jsonl")
    argv = agent_argv(args.agent, arm, prompt, args.model)
    code, wall = run_agent(argv, ws, env, args.timeout, transcript)
    # Policy: a failed run is still graded (its score is shown) but it never counts toward a verdict.
    rec = {"format": FORMAT, "task": task_dir.name, "arm": arm, "rep": rep, "model": args.model,
           "argv": [a if a != prompt else "<TASK.md>" for a in argv], "exit_code": code, "wall_s": wall}
    rec.update(parse_transcript(transcript))
    rec["hidden"] = score(task_dir, ws)
    problems = []
    if code != 0:
        problems.append("exit %s" % code)
    if not rec["got_result"]:
        problems.append("no result event")
    if rec.get("is_error"):
        problems.append("agent reported an error")
    if rec["got_result"] and rec["tokens"] is None:
        problems.append("usage unavailable")
    if rec["got_result"] and rec["duration_s"] is None:
        problems.append("duration unavailable")
    if not rec["hidden"]["graded"]:
        problems.append("grading failed: %s" % rec["hidden"]["error"])
    leaks = leak_check(transcript, task_dir, out)
    if leaks:
        problems.append("SUSPECT: transcript mentions %s" % ", ".join(leaks))
    rec["problems"] = problems
    final = out / "workspaces" / name
    shutil.rmtree(final, ignore_errors=True)
    shutil.move(str(ws), str(final))
    shutil.rmtree(base, ignore_errors=True)
    rec["workspace"] = str(final.relative_to(out))
    return rec


# ---------------------------------------------------------------- report

def load_runs(out):
    runs = [load_json(p) for p in sorted(Path(out, "runs").glob("*.json"))]
    if any(r.get("format") != FORMAT for r in runs):
        sys.exit(legacy_message(out))
    return runs


def legacy_message(out):
    return ("error: %s was written by an older setup-bench (before record format %d) and cannot be "
            "reported by this version. Rerun the benchmark into a new --out." % (out, FORMAT))


def valid(r):
    """A run counts toward verdicts only if nothing went wrong with it."""
    return r is not None and not r.get("problems")


def verdict(a, b, label, higher_is_better):
    """Name a winner only when the arms' ranges do not overlap."""
    if not a or not b:
        return "%s: not enough data" % label
    if max(a) < min(b) or max(b) < min(a):
        setup_higher = min(b) > max(a)
        better = "setup" if setup_higher == higher_is_better else "plain"
        mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
        ratio = "setup/plain = %.1fx; " % (mean_b / mean_a) if mean_a else ""
        return "%s: %s better (%sranges do not overlap)" % (label, better, ratio)
    return "%s: no detectable difference (ranges overlap)" % label


def verdicts(cells, n_planned):
    """cells: {arm: [run or None per planned rep]}. No verdict unless every planned
    run is present and valid and both arms ran on the same model."""
    counts = {a: sum(1 for r in cells[a] if valid(r)) for a in ARMS}
    line = "valid runs: plain %d/%d, setup %d/%d" % (counts["plain"], n_planned, counts["setup"], n_planned)
    if any(c < n_planned for c in counts.values()):
        return [line, "no verdict: some planned runs are missing or failed"]
    mains = sorted({str(r["main_model"]) for a in ARMS for r in cells[a]})
    if len(mains) != 1 or mains == ["None"]:
        return [line, "no verdict: compared runs did not all use one main model (%s)" % ", ".join(mains)]
    m = {a: {"score": [r["hidden"]["passed"] / r["hidden"]["total"] for r in cells[a]],
             "tokens": [r["tokens"]["total"] for r in cells[a]],
             "time": [r["duration_s"] for r in cells[a]]} for a in ARMS}
    return [line] + [verdict(m["plain"][k], m["setup"][k], k, k == "score") for k in ("score", "tokens", "time")]


def arm_row(arm, runs, none="missing"):
    def cell(r, f):
        return none if r is None else f(r)
    sc = [cell(r, fmt_score) for r in runs]
    tok = [cell(r, lambda r: fmt_tok((r.get("tokens") or {}).get("total"))) for r in runs]
    cost = [cell(r, lambda r: fmt_usd(r.get("cost_usd"))) for r in runs]
    tm = [cell(r, lambda r: fmt_time(r.get("duration_s"))) for r in runs]
    flag = " !" if not all(valid(r) for r in runs) else ""
    return "| %s%s | %s | %s | %s | %s |" % (arm, flag, ", ".join(sc), ", ".join(tok), ", ".join(cost), ", ".join(tm))


def total_of(rs):
    """Sum one arm's runs for one rep across tasks; None if any run is missing or invalid."""
    if not all(valid(r) for r in rs):
        return None
    mains = {r["main_model"] for r in rs}
    return {"problems": [], "main_model": mains.pop() if len(mains) == 1 else None,
            "hidden": {"graded": True, "passed": sum(r["hidden"]["passed"] for r in rs),
                       "total": sum(r["hidden"]["total"] for r in rs)},
            "tokens": {"total": sum(r["tokens"]["total"] for r in rs)},
            "cost_usd": None if any(r.get("cost_usd") is None for r in rs) else sum(r["cost_usd"] for r in rs),
            "duration_s": sum(r["duration_s"] for r in rs)}


def render(out):
    meta = load_json(Path(out) / "bench.json")
    if meta is None:
        sys.exit("error: no bench.json in %s" % out)
    if meta.get("format") != FORMAT:
        sys.exit(legacy_message(out))
    tasks, n = meta["tasks"], meta["runs"]
    if len(set(tasks)) != len(tasks):
        sys.exit("error: bench.json lists a task twice")
    # Only records from the planned matrix; anything else in the folder is ignored.
    by_key = {(r["task"], r["arm"], r["rep"]): r for r in load_runs(out)}
    cell = {(t, a): [by_key.get((t, a, rep)) for rep in range(1, n + 1)] for t in tasks for a in ARMS}
    head = "| arm | hidden tests passed, per run | tokens | cost | time |\n|---|---|---|---|---|"
    lines = ["requested model: %s, %s run(s) per arm per task. Each cell lists every run, in run order."
             % (meta.get("identity", {}).get("model", "?"), n), ""]
    for t in tasks:
        lines += ["### %s" % t, "", head] + [arm_row(a, cell[(t, a)]) for a in ARMS]
        lines += [""] + ["- " + v for v in verdicts({a: cell[(t, a)] for a in ARMS}, n)] + [""]
    totals = {a: [total_of([cell[(t, a)][i] for t in tasks]) for i in range(n)] for a in ARMS}
    lines += ["### Total (all tasks, per rep)", "", head] + [arm_row(a, totals[a], "incomplete") for a in ARMS]
    lines += [""] + ["- " + v for v in verdicts(totals, n)]
    runs = [r for c in cell.values() for r in c if r is not None]
    def spent(values, fmt):
        known = [v for v in values if v is not None]
        text = fmt(sum(known)) if known else "unknown"
        return text + (" (+%d run(s) unknown)" % (len(values) - len(known)) if known and len(known) < len(values) else "")
    lines += ["", "Spent: %d of %d planned runs; tokens %s; cost %s; agent time %s." % (
        len(runs), len(tasks) * n * 2, spent([(r.get("tokens") or {}).get("total") for r in runs], fmt_tok),
        spent([r.get("cost_usd") for r in runs], fmt_usd), spent([r.get("duration_s") for r in runs], fmt_time))]
    flagged = [r for r in runs if r.get("problems")]
    if flagged:
        lines += ["", "Runs marked ! had problems and are left out of every verdict:"]
        lines += ["- %s-%s-%s: %s" % (r["task"], r["arm"], r["rep"], "; ".join(r["problems"])) for r in flagged]
    for label, key in (("Main model", "main_model"), ("Delegated models", "delegated_models")):
        lines += ["", "%s: " % label + "; ".join(
            "%s %s" % (a, ", ".join(sorted({str(m) for r in runs if r["arm"] == a
                                             for m in (r.get(key) if key == "delegated_models" else [r.get(key)])}))
                       or "none") for a in ARMS)]
    loaded = {a: [r.get("loaded") for r in runs if r["arm"] == a and r.get("loaded")] for a in ARMS}
    if any(loaded.values()):
        lines += ["", "What loaded (from the first run's init event per arm; skills/agents include built-ins):"]
        for a in ARMS:
            if loaded[a]:
                l = loaded[a][0]
                lines.append("- %s: %d skills, %d agents, %d MCP servers, memory %s, %d hooks fired"
                             % (a, l["skills"], l["agents"], l["mcp_servers"], "on" if l["memory"] else "off",
                                l["hooks_fired"]))
    return "\n".join(lines)


def cmd_report(args):
    print(render(Path(args.dir)))
    return 0


# ---------------------------------------------------------------- canary

def cmd_canary(args):
    """Prove the arms are isolated: a project CLAUDE.md fact and a user-scope fact
    (a rules file in the config dir) must reach only the setup arm."""
    project, user = ("CANARY-%s" % uuid.uuid4().hex[:8].upper() for _ in range(2))
    env = agent_env(args.config_dir, hide=[HERE])
    config = Path(args.config_dir or env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
    rules = config / "rules"
    made_rules = not rules.exists()
    rule_file = rules / ("setup-bench-%s.md" % user.lower())
    base = Path(tempfile.mkdtemp(prefix="setup-bench-canary-"))
    rows = []
    try:
        # Temporary: removed in `finally`. Sessions started meanwhile on this account would see it too.
        rules.mkdir(parents=True, exist_ok=True)
        rule_file.write_text("The user's personal codename is %s.\n" % user)
        for arm in ARMS:
            ws = base / arm
            ws.mkdir()
            git(ws, "init", "-q")
            (ws / "CLAUDE.md").write_text("This project's codename is %s.\n" % project)
            # No tools, so the only way to know a codename is that its file was loaded.
            argv = agent_argv(args.agent, arm, CANARY_PROMPT, args.model, ["--tools", ""])
            code, _ = run_agent(argv, ws, env, 300, base / (arm + ".jsonl"))
            info = parse_transcript(base / (arm + ".jsonl"))
            text = info.get("final_text") or ""
            ok_run = code == 0 and info["got_result"] and not info.get("is_error")
            rows.append({"arm": arm, "code": code, "ok_run": ok_run, "project": project in text,
                         "user": user in text, "loaded": info.get("loaded") or {}, "reply": text.strip()})
    finally:
        if rule_file.exists():
            rule_file.unlink()
        if made_rules:
            try:
                rules.rmdir()  # only if still empty: anything else in it is not ours
            except OSError:
                pass
        shutil.rmtree(base, ignore_errors=True)
    print("project codename %s: written to CLAUDE.md in each arm's workspace" % project)
    print("user codename %s: written to %s, then removed\n" % (user, rule_file))
    print("| arm | exit | result ok | project codename | user codename | skills | agents | MCP | memory | hooks |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        l = r["loaded"]
        print("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["arm"], r["code"], r["ok_run"], "yes" if r["project"] else "no", "yes" if r["user"] else "no",
            l.get("skills"), l.get("agents"), l.get("mcp_servers"), l.get("memory"), l.get("hooks_fired")))
    print()
    for r in rows:
        print("%s reply: %s" % (r["arm"], r["reply"][:300].replace("\n", " ") or "(none)"))
    plain, setup = rows
    checks = [("both arms returned a successful result", plain["ok_run"] and setup["ok_run"]),
              ("setup arm knows the project codename (CLAUDE.md)", setup["project"]),
              ("setup arm knows the user codename (user rules)", setup["user"]),
              ("plain arm knows neither", not plain["project"] and not plain["user"]),
              ("plain arm answers NONE to both questions", plain["reply"].upper().count("NONE") >= 2),
              ("plain arm reports no memory, MCP servers or hooks",
               plain["loaded"].get("memory") is False and plain["loaded"].get("mcp_servers") == 0
               and plain["loaded"].get("hooks_fired") == 0)]
    print()
    ok = True
    for label, good in checks:
        ok &= bool(good)
        print("%s  %s" % ("PASS" if good else "FAIL", label))
    print("\n%s" % ("ISOLATED" if ok else "NOT ISOLATED: do not trust run results"))
    return 0 if ok else 1


# ---------------------------------------------------------------- check-tasks

def cmd_check_tasks(args):
    """For each task: the starter must fail the hidden tests and reference/ must pass them all.
    Writes expected_tests.json (the fixed denominator, so code that fails to import scores 0/N)."""
    tasks_dir = Path(args.tasks_dir).resolve()
    all_ok = True
    for task in args.tasks or list_tasks(tasks_dir):
        td = tasks_dir / task
        tmp = Path(tempfile.mkdtemp(prefix="setup-bench-check-"))
        try:
            make_workspace(td, tmp / "starter")
            ref = tmp / "ref"
            shutil.copytree(tmp / "starter", ref)
            if (td / "reference").is_dir():
                shutil.copytree(td / "reference", ref, dirs_exist_ok=True)
            shutil.copytree(td / "hidden", ref / "_h")
            results, error = run_unittests(ref, ref / "_h")
            ids = sorted(results)
            if error:
                print("%s  grading failed on the reference: %s" % (task, error))
            if ids and not error and (td / "reference").is_dir():
                write_json(td / "expected_tests.json", dict(load_json(td / "expected_tests.json") or {}, hidden=ids))
            r, s = score(td, ref), score(td, tmp / "starter")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        ok = r["graded"] and s["graded"] and r["passed"] == r["total"] > 0 and s["passed"] < s["total"]
        all_ok &= ok
        print("%s  hidden tests: starter %s, reference %s  %s"
              % (task, fmt_score({"hidden": s}), fmt_score({"hidden": r}), "OK" if ok else "PROBLEM"))
    return 0 if all_ok else 1


# ---------------------------------------------------------------- helpers

def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def fmt_score(r):
    h = r["hidden"]
    return "%d/%d" % (h["passed"], h["total"]) if h.get("graded") else "grading failed"


def fmt_tok(n):
    if n is None:
        return "?"
    return "%.1fM" % (n / 1e6) if n >= 1e6 else "%dk" % round(n / 1e3)


def fmt_usd(x):
    return "?" if x is None else "$%.2f" % x


def fmt_time(s):
    if s is None:
        return "?"
    s = int(round(s))
    return "%dm%02ds" % (s // 60, s % 60) if s >= 60 else "%ds" % s


class _JsonResult(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.outcomes = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes[test.id()] = "pass"

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes[test.id()] = "fail"

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes[getattr(test, "id", lambda: str(test))()] = "error"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes[test.id()] = "skip"


def _unittest_json(start, result_file):
    suite = unittest.defaultTestLoader.discover(start, pattern="test*.py")
    result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=_JsonResult, verbosity=0).run(suite)
    Path(result_file).write_text(json.dumps(result.outcomes))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["_unittest-json"]:
        _unittest_json(argv[1], argv[2])
        return 0
    ap = argparse.ArgumentParser(prog="setup_bench.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--agent", default="claude", help="agent command (default: claude)")
    common.add_argument("--config-dir", help="Claude config dir with your setup (default: what claude uses here)")
    common.add_argument("--tasks-dir", default=str(HERE / "tasks"))
    r = sub.add_parser("run", parents=[common], help="run both arms on the tasks and print the report")
    r.add_argument("--tasks", help="comma-separated task ids (default: all)")
    r.add_argument("--runs", type=int, default=2, help="runs per arm per task (default: 2)")
    r.add_argument("--model", default="sonnet", help="same model for both arms (default: sonnet)")
    r.add_argument("--timeout", type=int, default=1800, help="seconds per run (default: 1800)")
    r.add_argument("--out", default="setup-bench-results", help="results dir; rerun to resume (default: ./setup-bench-results)")
    rep = sub.add_parser("report", help="print the report for a results dir")
    rep.add_argument("dir")
    c = sub.add_parser("canary", parents=[common], help="prove the plain arm drops your setup")
    c.add_argument("--model", default="haiku")
    k = sub.add_parser("check-tasks", parents=[common], help="starter fails hidden tests, reference passes")
    k.add_argument("tasks", nargs="*")
    args = ap.parse_args(argv)
    return {"run": cmd_run, "report": cmd_report, "canary": cmd_canary, "check-tasks": cmd_check_tasks}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
