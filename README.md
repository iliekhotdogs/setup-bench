# setup-bench

**Does your Claude Code setup (skills, plugins, `CLAUDE.md`, memory, hooks,
MCP servers) get better results than a plain agent, and what does it cost?**

Most people stack skills and plugins without ever measuring them. setup-bench
gives the same coding tasks to two arms and scores both with hidden tests
that are never copied into the agent's workspace (they are still on the same
disk; see [Limits](#limits)):

- **plain**: a headless `claude --safe-mode` run, which turns off your
  customizations (see [What safe mode leaves on](#what-safe-mode-leaves-on)).
- **setup**: the same headless `claude` run without `--safe-mode`, so
  everything you have configured loads.

Both arms get the same requested flags (model, permission mode, output
format), the same prompt and the same starter repo. It prints score, tokens,
cost and time per arm, and it refuses to name a winner for a task (or for the
total) when the runs overlap, when one of its planned runs is missing or
failed, or when the compared runs did not all use one main model.

## Result so far: no quality difference, about 2x tokens

One developer's real setup (3 enabled plugins, 130 skills including
built-ins, session hooks, an MCP server, a global `CLAUDE.md` and auto memory)
against plain Claude Code on T4, four runs per arm, `--model sonnet` for both
(every run used `claude-sonnet-5-5`, Claude Code 2.1.337). Command:
`python3 setup_bench.py run --tasks T4 --runs 4`. Report, trimmed to the task:

```
requested model: sonnet, 4 run(s) per arm per task. Each cell lists every run, in run order.

### T4

| arm | hidden tests passed, per run | tokens | cost | time |
|---|---|---|---|---|
| plain | 8/10, 8/10, 8/10, 8/10 | 72k, 74k, 74k, 74k | $0.16, $0.12, $0.11, $0.11 | 33s, 33s, 32s, 33s |
| setup | 8/10, 8/10, 8/10, 8/10 | 148k, 112k, 113k, 189k | $0.21, $0.17, $0.17, $0.18 | 29s, 31s, 28s, 34s |

- valid runs: plain 4/4, setup 4/4
- score: no detectable difference (ranges overlap)
- tokens: plain better (setup/plain = 1.9x; ranges do not overlap)
- time: no detectable difference (ranges overlap)

Spent: 8 of 8 planned runs; tokens 854k; cost $1.23; agent time 4m14s.

What loaded (from the first run's init event per arm; skills/agents include built-ins):
- plain: 20 skills, 4 agents, 0 MCP servers, memory off, 0 hooks fired
- setup: 130 skills, 13 agents, 1 MCP servers, memory on, 3 hooks fired
```

What it shows, for this setup on this task:

- **No quality gain and no quality loss.** All eight runs failed the same two
  hidden tests: both arms left T4's seeded `add_months()` December bug in
  place every time.
- **About 2x the tokens** for the setup arm (112k-189k against 72k-74k),
  about 1.5x the list-price cost, and no detectable time difference.

A warning about small samples, from the same task. An earlier run of this
setup, with three more plugins enabled at the time, scored plain 10/10 twice
and setup 8/10 twice: plain fixed the December bug both times and setup
missed it both times. That looked like the setup hurting quality. It did not
hold up: with the same task files, CLI version and model, the plain arm (which
loads no plugins, so the plugin change cannot affect it) then missed the bug
4 of 4 times. The earlier gap is best read as run-to-run variance. Two runs
per arm whose ranges do not overlap is a hint, not proof.

What it does not show:

- Anything general. One small Python task and one person's setup.
- Why the setup costs more tokens. The tool measures outcomes, not causes;
  the events do not say which part of the setup the extra input came from.
- Value on other work. A small task says nothing about the long,
  multi-session work many setups are built for.

## Quickstart

Needs Python 3.9+ and a logged-in Claude Code CLI (`claude`). No other dependencies.

```sh
git clone <this repo> setup-bench && cd setup-bench
python3 setup_bench.py canary                    # ~1 cent: checks the arms are isolated
python3 setup_bench.py run --tasks T1,T4         # 2 tasks x 2 arms x 2 runs = 8 agent runs
```

`run` prints one line per agent run as it goes, then the report. Results land
in `./setup-bench-results/` (`--out` to change): one JSON record and the full
stream-json transcript per run, plus the final workspace. Rerun the same
command to resume after an interruption; finished runs are skipped.
`python3 setup_bench.py report DIR` reprints the report.

Options worth knowing:

| Option | Default | |
|---|---|---|
| `--tasks` | all four | comma-separated task ids |
| `--runs` | 2 | runs per arm per task |
| `--model` | `sonnet` | passed to both arms. It is an alias; the report shows the model each run actually used and gives no verdict if they differ |
| `--config-dir` | what `claude` uses in your shell | the Claude config dir that holds your setup |
| `--timeout` | 1800 | seconds per run |
| `--agent` | `claude` | the agent command; the test suite swaps in a fake |

## How it works

1. **Isolation.** The only flag that differs between the arms is
   `--safe-mode`, Claude Code's documented switch that starts "with all
   customizations (CLAUDE.md, skills, installed plugins, hooks, MCP servers,
   custom commands and agents, output styles ...) disabled" while auth and
   model selection keep working. `canary` checks it on your machine: it writes
   one codename into a project `CLAUDE.md` and another into a temporary
   user-scope rules file in your config dir (`rules/`; the probe file is
   removed afterwards, and `rules/` too only if the canary created it and it
   is still empty), then asks each arm for both codenames with built-in tools
   turned off (`--tools ""`; MCP tools are not covered by that flag). It is a
   probe of whether those two files reach each arm. Both arms must return a
   successful result; only the setup arm may know either codename, and the
   plain arm must answer NONE to both questions. It prints
   each arm's reply and what the init event says loaded (skills, agents, MCP
   servers, memory, hooks fired). Every benchmark run records the same init
   data, and the report prints it.
2. **Hidden tests.** Each run gets a fresh git repo in the system temp dir
   holding only the task's `starter/`, so no `CLAUDE.md` from a parent folder
   leaks in. The agent starts there with `PWD` set to it and with no
   environment variable pointing at this checkout or the results folder.
   After the agent exits, the finished code is copied elsewhere and the task's
   `hidden/` tests run against the copy in a child Python process that writes
   its results to a file. The submitted code and the hidden tests run in that
   same child process, so code that wanted to could tamper with its own grade;
   the result file only protects grading from ordinary stray output. Every
   task needs a valid `expected_tests.json` (a list of unique hidden test ids),
   checked for every task before the first agent call, so a module that fails
   to import scores 0/N rather than shrinking N. A grading crash is reported
   as "grading failed", not as failed tests.
3. **Cost.** Tokens (input, output, cache read, cache write, summed over every
   model used, subagents included), dollar cost and duration come from the
   agent's own `result` event (`--output-format stream-json`), and time is
   only ever that duration. A run with no result, or a result without
   per-model usage, shows `?` and counts as failed, never as zero; the spend
   summary adds up only known values and says how many were unknown. The dollar
   figure is Claude Code's list-price estimate; on a subscription you are not
   billed it, but it is a fair common unit. Each run records its main model
   (what the session's init event reports, not the alias requested) and any
   delegated models (other models in its usage, such as subagents); the
   report lists both.
4. **Fair order.** Runs go one at a time and alternate arms
   (plain, setup, setup, plain, ...) so rate limits and time-of-day drift hit
   both arms alike.
5. **Honest verdicts.** For score, tokens and time, an arm is called better
   only when its range (min to max over runs) does not overlap the other
   arm's. Otherwise the report says **no detectable difference**. With two runs
   per arm this is a low bar for spotting big effects, not a significance test.
   A task's verdicts need all of that task's planned runs present and
   problem-free, and one main model across every compared run in both arms.
   The total's verdicts need every planned run of every task. Otherwise the
   report shows the completion counts and says **no verdict**. So a complete
   task can still get a verdict while another task is incomplete.
6. **Failed runs.** A run that exits nonzero, times out, reports an error, has
   no usage data, fails grading or is flagged by the leak check is still
   graded, and its score is shown with a `!`, but it is left out of every
   verdict. Rerun with a new `--out` (or delete that run's records) to replace
   it.
7. **Resume.** `bench.json` records the experiment: requested model, timeout,
   agent command and its `--version`, config dir, a hash of the config's
   `settings.json`, `settings.local.json`, `CLAUDE.md`,
   `plugins/installed_plugins.json` and its `rules/`, `skills/`, `agents/`,
   `commands/` and `output-styles/` folders, arm flags, prompt suffix and a
   hash of every task folder. Rerunning into the same `--out` resumes only if
   all of that matches, and run records without a `bench.json` are refused;
   otherwise it stops before touching anything. A resume cannot detect changes
   to auto memory, files a `CLAUDE.md` imports, plugin code updated in place,
   managed settings or anything outside the config dir.

## How this differs from `claude plugin eval`

`claude plugin eval` measures **one plugin**: it runs the plugin's own eval
suite with and without that plugin. Its docs say personal and project
configuration does not load in those runs, its graders are regex, tool-use,
file-exists and LLM-judge checks (no custom code graders), and its report
gives cost per case and a mean score per case.

setup-bench measures **your whole setup at once** (every plugin, skill, hook,
`CLAUDE.md` and memory you actually run with) against none of it, scores real
coding tasks with hidden unit tests, and reports tokens, cost and time for
each arm with the run-to-run spread. Use `plugin eval` to test a plugin you
are building; use setup-bench to decide whether your daily setup earns its
keep.

## Tasks

Four Python 3.9 tasks, each a folder with `TASK.md` (the prompt), `starter/`
and `hidden/` tests. See [tasks/README.md](tasks/README.md) for what each one
tests and how to add your own (no code change needed).

| Task | What the agent must do | Hidden tests |
|---|---|---|
| T1 | Fix caret ranges in a small semver library (~630 lines) | 23 |
| T2 | Add date-range filters and midnight splitting to a time-tracker CLI (~1,060 lines) | 22 |
| T3 | Add invoicing (schema migration, billing rules, two commands) to the same CLI | 20 |
| T4 | Add mid-cycle plan changes to a billing module with seeded traps (~320 lines) | 10 |

## What safe mode leaves on

Per Claude Code's docs, `--safe-mode` keeps auth, model selection, built-in
tools, built-in plugins and permissions. Admin-managed policy settings, managed
hooks and the hooks of force-enabled managed plugins, and organization mods
also stay on, so they apply to the plain arm too. The docs give no
byte-for-byte guarantee about the system prompt, so "plain" means "a headless
safe-mode run under the same requested flags", not a proven identical
baseline. A setup hook can also change what the agent may do (for example deny
a command) under the same reported permission mode; that is part of what is
being measured.

## Limits

- **Small samples.** Agent runs vary a lot. Two runs per arm detect only large
  differences; "no detectable difference" does not mean "no difference".
  More runs cost more, linearly.
- **Python tasks only**, scored by `unittest`. Hidden tests measure
  correctness against the prompt, not code quality, communication or how well
  the agent pushed back (T4's conflicting requirement is not scored).
- **Claude Code only.** The arms depend on `claude -p`, `--safe-mode` and the
  stream-json result event.
- **Not a security boundary.** The hidden tests stay out of the agent's
  workspace and environment, but they are on the same disk under the same
  user, and both arms run with shell access. An agent, skill or hook that goes
  looking can still find them, or earlier runs' results. The leak check only
  scans the transcript for their paths, so it is advisory: it catches an agent
  that names them, not one that reads them quietly. Flagged runs are left out
  of verdicts.
- **Setup = your config dir.** Anything outside Claude Code's config (shell
  aliases, environment variables) applies to both arms.
- **Permissions.** Both arms run with `--permission-mode bypassPermissions` in
  a throwaway temp repo, so the agent can run tests unattended. Hooks and
  skills in your setup run with your user's rights, as they do day to day.
- **Model requested, not pinned.** Both arms get the same `--model` value,
  which overrides a `model` in your settings. An alias can resolve to
  different models over time, so the report checks the main model each run
  used. Settings that change effort or thinking are part of your setup and do
  apply to the setup arm.

## Tests

```sh
python3 -m unittest discover -s tests
```

The suite runs the whole pipeline against `tests/fake_agent.py`, a stand-in
that speaks the same stream-json and honours `--safe-mode`, so it uses no
model and costs nothing. It checks that the hidden tests never reach the
agent's workspace or environment; that crashed, missing or usage-less runs
and mismatched models block verdicts; that a resume refuses a changed model,
CLI version or task; that grading survives stray output and tells a grading
crash from failed tests; that duplicate task ids, bad manifests, orphaned or
old-format records and changed config files are refused; that unknown spend
is never counted as zero; and that the canary fails on a leaky plain arm, a
crashed arm, a blank plain reply or a user scope that never loads, and never
deletes a rule it did not write.

## Why this exists

An earlier 16-run study with the same four tasks compared a multi-agent
workflow against one plain agent. The workflow tied on small tasks, cost 4x to
6x more on the big ones, and only its cross-vendor review step added quality.
Few people measure their own setup this way; this tool makes it one command.
