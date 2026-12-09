# setup-bench

One-file CLI (`setup_bench.py`, Python 3.9+, stdlib only) that runs Claude Code
headless on each task twice: plain (`--safe-mode`) and with the user's setup,
scores with hidden tests, reports score, tokens, cost and time.

- Tests (no model, fake agent): `python3 -m unittest discover -s tests`
- Task suite check (starter fails, reference passes): `python3 setup_bench.py check-tasks`
- Arm isolation check (uses a cheap haiku call per arm): `python3 setup_bench.py canary`
- Task format: [tasks/README.md](tasks/README.md). Usage and limits: [README.md](README.md).

Never copy `tasks/*/hidden`, `reference` or `expected_tests.json` into an agent
workspace, and never run a benchmark from a session that has this repo open.
