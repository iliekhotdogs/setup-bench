#!/usr/bin/env python3
"""Stand-in for `claude -p ... --output-format stream-json`. Costs nothing.

Behaves like the real CLI where the benchmark can tell:
- without --safe-mode it "loads the setup": obeys CLAUDE.md in its cwd, reports
  extra skills, memory, MCP and hooks in its init event;
- with --safe-mode it loads none of that.
- it reads user-scope rules from $CLAUDE_CONFIG_DIR/rules/*.md unless --safe-mode.
FAKE_SOLVE=<arm>[,<arm>] copies the task's reference/ into the cwd for those
arms (FAKE_TASKS_DIR points at a copy of the tasks dir outside the checkout,
since the benchmark strips variables that point into the checkout).
FAKE_CRASH=<arm> makes that arm exit 1 after editing, with no result event.
FAKE_MODEL_<ARM> sets that arm's main model; FAKE_DELEGATE adds a delegated
model to modelUsage; FAKE_BLANK=<arm> gives an empty canary reply.
"""
import json
import os
import shutil
import sys
from pathlib import Path

args = sys.argv[1:]
if args == ["--version"]:
    print(os.environ.get("FAKE_VERSION", "fake-agent 1.0"))
    sys.exit(0)
plain = "--safe-mode" in args
arm = "plain" if plain else "setup"
prompt = args[args.index("-p") + 1]
cwd = Path.cwd()


def emit(ev):
    print(json.dumps(ev), flush=True)


if not plain:
    emit({"type": "system", "subtype": "hook_started", "hook_name": "SessionStart:startup"})
model = os.environ.get("FAKE_MODEL_" + arm.upper(), "fake-model")
emit({"type": "system", "subtype": "init", "model": model,
      "skills": ["builtin"] * 5 + ([] if plain else ["user-skill"] * 3),
      "agents": ["general-purpose"] + ([] if plain else ["my-agent"]),
      "mcp_servers": [] if plain else [{"name": "x"}],
      "memory_paths": None if plain else {"auto": "/mem"}})

if arm in os.environ.get("FAKE_SOLVE", "").split(","):
    ref = Path(os.environ["FAKE_TASKS_DIR"]) / cwd.name / "reference"
    shutil.copytree(ref, cwd, dirs_exist_ok=True)

if arm in os.environ.get("FAKE_CRASH", "").split(","):
    sys.exit(1)

reply = "done"
if "codename" in prompt:
    known = []
    if not plain:
        files = [cwd / "CLAUDE.md"] + sorted(Path(os.environ.get("CLAUDE_CONFIG_DIR", "/nonexistent"), "rules").glob("*.md"))
        known = [f.read_text().split("codename is ")[-1].strip().rstrip(".") for f in files if f.exists()]
    reply = " ".join(known) or "Project: NONE. Personal: NONE."
    if arm in os.environ.get("FAKE_BLANK", "").split(","):
        reply = ""

big = 1 if plain else 3  # the setup arm spends more
usage = {"inputTokens": 10 * big, "outputTokens": 100 * big, "cacheReadInputTokens": 1000 * big,
         "cacheCreationInputTokens": 0}
per_model = {model: usage}
if os.environ.get("FAKE_DELEGATE"):
    per_model[os.environ["FAKE_DELEGATE"]] = dict(usage)
emit({"type": "result", "subtype": "success", "is_error": False, "result": reply,
      "duration_ms": 1000 * big, "num_turns": 2, "total_cost_usd": 0.01 * big,
      "modelUsage": per_model})
