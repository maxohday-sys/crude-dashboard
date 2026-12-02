# Project rules: crude_dashboard

- Purpose: modular oil-market indicators. Each indicator is independent and returns the standard output: current value, percentile vs history, change since last week, flag, source, timestamp, status ("ok" or "data missing").
- Never fabricate, estimate or forward-fill data. If data is missing or inconsistent, stop and report it.
- Files in data/raw/ are read-only: never modify, rename or delete them.
- Write tests first, and run them before reporting a phase complete.
- No look-ahead: a calculation for date t may only use data publicly available at t. Respect publication lags.
- Prefer transparent calculations. Document every assumption in docs/.
- Work in phases from the spec in docs/. At the end of each phase, stop and report: what was built, what was verified, problems found. Do not start the next phase.
- Ask before assuming anything unclear.
- Never read, print or commit secrets (.env files, tokens, API keys).

## What this project is

A modular oil-market dashboard of eight independent indicators: futures, positioning
and flows, inventory, options, spot price, production, refinery runs and products,
demand. It flags changes, contradictions between indicators and disconfirming
evidence. It is evidence for commodities
trading job applications, so every design choice must be explainable and defensible.
Reports to Max are in plain English with key numbers Max can check.

What is built and its status: docs/handoff.md and PLAN.md. Spot price: what exists is the
package src/crude_dashboard/indicators/spot_price/ (build, config, loader, percentiles,
table; A37-A41), its tests in tests/indicators/spot_price/, and two output files,
data/processed/spot_price_daily.csv and spot_price_percentiles.csv (last built 28 Oct 2026).
It is provisional, to be redesigned by Max, shown as not built on the dashboard page (A120):
do not suggest changes to it, and do not design or extend it.

## Scope of this workflow

**This workflow (PLAN.md, the reviewer subagent, the working rules below) currently
applies to the futures indicator**, Phase 1 follow-ups and Phase 2 onward, **to one
positioning and flows block, the dashboard readiness block** (steps R1-R5 in PLAN.md;
scope decision by Max, 18 Nov 2026), **to one dashboard block, "dashboard page v1"**
(D steps in PLAN.md; scope decision by Max, 19 Nov 2026), **to one export block,
"public export"** (X steps in PLAN.md; scope decision by Max, 20 Nov 2026), **to one
dashboard block, "dashboard presentation"** (V steps in PLAN.md; scope decision by Max,
20 Nov 2026): a presentation pass on the dashboard page that changes no number, no
indicator and no file the page reads, **and to the inventory indicator** (I steps in
PLAN.md; spec docs/inventory_spec.md; scope decision by Max, 20 Nov 2026). Inventory uses
free public sources only, which Max downloads himself; Claude Code never fetches anything.
Its code lives in src/crude_dashboard/indicators/inventory/ only, with its tests and docs.
Its only link to another module is that component 5 reads the futures output files in
data/processed/ as read-only data; it never imports futures code. The page only
reads the output files the futures and positioning indicators already write; it never
recomputes an indicator's numbers, and a missing file shows "not available". Its stale rule
and single flag rule are proposed to Max, not chosen. The public export builds a clean copy
of finished, reviewed work in a separate folder outside this repo, for Max to publish;
Claude Code never pushes it or anything else. Out of scope: every other indicator except
inventory (the page shows them only as "not built" placeholders), the China inventory slot's
method (Max agrees it separately), spot price, any other positioning work
(including positioning Phase 6), and the direction signal. Do not plan them.
The Details pages redesign (block h, steps H1-H5 in PLAN.md; Max, 21 Nov 2026, A140) runs under the same rules as the V steps.

## Blocks (Max, 20 Nov 2026, A122)

- A new session starts by reading CLAUDE.md, PLAN.md and docs/handoff.md.
- The block queue is in PLAN.md ("Block queue"). Only one block is active at a time.
- A block starts only when `git status` is clean, and ends with a commit and a clean tree.

## Where things are

- Session context and history: docs/handoff.md (read it first). Steps and status:
  PLAN.md. Do not duplicate one in the other.
- Architecture, layout and shared conventions: docs/architecture.md.
- Every decision with its evidence: docs/assumptions.md (numbered; the next free number is
  after the last entry there).
- Futures spec, decided and open items: docs/brent_futures_spec.md (draft).
- Inventory spec, decided and open items: docs/inventory_spec.md (draft, written in I0).

## Architecture in brief (details in docs/architecture.md)

- `src/crude_dashboard/core/`: shared code only (IndicatorOutput, paths, TOML config,
  DataError, prior_stats, core/sources/eia_spot.py). Code moves to core only when a
  second indicator needs it.
- `src/crude_dashboard/indicators/<name>/`: one package per indicator with its own
  config.toml. Indicators import core only, never each other
  (tests/test_architecture.py enforces this).
- Futures package: config.toml, calendar.py (ICE trading and London banking days),
  contracts.py, loader.py, validation.py, build.py.
- data/ is gitignored. data/raw/<source>/ is read-only; dated copies live in
  *_archive/ folders that loaders never read. Outputs go to data/processed/.
- Futures key decisions: see the "Decided" section of docs/brent_futures_spec.md and
  docs/assumptions.md from A51 onward.
- Bloomberg: terminal access ends June 2027. Every pull is archived as an identical
  dated copy in data/raw/bloomberg_archive/; the raw workbook stays gitignored and its
  SHA-256 is recorded (spec and tests/indicators/futures/test_real_pull.py).

## Coding conventions (confirmed against the code)

- Python 3.11.7 (Anaconda), pandas 2.1.4, pytest 7.4.0; TOML via stdlib `tomllib`.
  Modules start with `from __future__ import annotations` and a docstring saying what
  the module does; build modules give their run command in the docstring.
- Parameters and dated facts live in the indicator's config.toml, with comments citing
  the source and the date it was read. Never hard-code them in code.
- A blocking data problem raises `DataError`. Builds validate first and write nothing
  on failure; files are written to `<name>.tmp` then replaced; CSVs use `na_rep=""`
  and `\n` line endings; reruns are byte-identical.
- Contract counts use pandas nullable `Int64`; blanks stay `<NA>`.
- Percentiles and z-scores follow the shared conventions in docs/architecture.md
  (mid-rank, prior values only, daily windows 756 expanding / 1,260 rolling).
- Known issues stay in the data and are labelled; a known issue that stops matching
  the data stops the build.
- Tests: synthetic data only in unit tests, built in conftest.py and labelled
  SYNTHETIC; real-data tests skip when data/ is absent (`requires_pull`) and pin the
  pull's SHA-256. Truncate-and-recompute tests prove no look-ahead.
- Key figures are checked independently with plain pandas/openpyxl code that imports no
  project code.
- Every indicator states the unit of its `change_since_last_period`. For futures
  (daily) it is the change in the M1-M6 spread (near minus far) over 5 ICE trading
  days, in $/bbl (decided by Max 17 Nov 2026, A80), measured on the rolled M1-M6
  (decided by Max, A88).
- New assumptions are numbered in docs/assumptions.md; the futures spec is updated when
  a decision is made.
- Commit messages: short, prefixed by indicator and phase, e.g. "Futures Phase 1:
  contract table, loader and validation" or "Futures: ...".
- Terminal commands given to Max are single lines, no heredocs.

## Commands (run from the repo root)

- Full test suite: `python -m pytest -q`
- Futures tests only: `python -m pytest -q tests/indicators/futures`
- Architecture rule test: `python -m pytest -q tests/test_architecture.py`
- Futures build (validates first): `PYTHONPATH=src python -m crude_dashboard.indicators.futures.build`
- Futures build with a Phase 4 backtest rerun (only when Max asks, A138, A139): `PYTHONPATH=src python -m crude_dashboard.indicators.futures.build --rerun-backtest`

No install step: pyproject.toml puts src/ on the pytest path. Latest test count:
docs/handoff.md.

## Commits

- For PLAN.md steps, working rule 4 below applies: commit after each passing step.
  This overrides docs/handoff.md's "commit only when I ask" for that work only.
- For anything outside PLAN.md steps, commit only when Max asks.
- Always stage files by name; never commit anything from data/ or anything gitignored.
- A block never crosses a phase boundary (the original rule above: stop at the end of
  each phase). If the steps Max names cross one, stop at the end of the phase, report,
  and wait for Max.

## Working rules

1. Work one PLAN.md step at a time. A block of work is the steps I name when I start it. If I name none, do one step and stop.
2. Before coding a step, state a short plan and check it for obvious flaws before you start.
3. After coding, run the full test suite, then invoke the reviewer subagent. Fix what it finds and repeat until it passes. Maximum 3 rounds. After that, stop and report the disagreement to me, with both positions.
4. After each passing step, tick it off in PLAN.md and git commit with a clear message. Stage files by name. Never use git add -A or git add . Never push. Never commit anything gitignored, including data files.
5. Stop and ask me before: changing the architecture or any recorded decision or assumption, adding a major dependency, deleting files, or anything that needs credentials. Never ask for or store tokens or keys.
6. Never design, plan or start any other indicator. I architect each new indicator myself at the start. If a futures step seems to need another indicator, stop and ask me. Exceptions: the positioning dashboard readiness block (R1-R5 in PLAN.md), the dashboard page v1 block, which only reads existing output files and designs no indicator, the public export block, which copies finished work and designs no indicator, the dashboard presentation block, which changes only how the page shows what it already reads, and the inventory indicator (I steps), which Max architected on 20 Nov 2026 (docs/inventory_spec.md).
7. Do not change positioning code or shared core code without asking me first. If a futures step needs a core change, stop and ask. Exception: the positioning dashboard readiness block (R1-R5 in PLAN.md) may change positioning code and its tests as its steps require; core still needs my approval, and that block never touches futures files. The dashboard page v1 block changes no indicator code (futures, positioning or spot price), and no core code without my approval. The public export block changes no indicator or core code; its only test change is X1's (the figures in tests/indicators/futures/test_ice_check.py). The dashboard presentation block changes only the dashboard package (src/crude_dashboard/dashboard/), its tests and docs: no indicator or core code and no file in data/. The inventory block (I steps) changes only src/crude_dashboard/indicators/inventory/, tests/indicators/inventory/ and docs: no futures, positioning, spot price or core code without asking me first, and no dashboard code until I approve its dashboard step. It may read futures output files in data/processed/ (never futures code). A code commit in it waits until the full suite is green; docs-only commits may go in with the suite's known failures named in the message.
8. Never edit raw data files. At the end of each block, update docs/handoff.md.
9. At the end of a block of work, give me a short report in plain English: what was built, what passed (with the key numbers so I can check them), what is uncertain, and the next step. If I need to run a terminal command, give it as a single line with no heredocs.
10. If PLAN.md, CLAUDE.md, the spec and the assumptions conflict, or a step's acceptance criteria cannot be checked as written, stop and ask me instead of choosing.
