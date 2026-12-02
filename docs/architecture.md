# Architecture

The repo holds independent oil-market indicators that feed one dashboard. Planned
indicators (about eight): futures, positioning, inventory, options, spot price,
production, refinery runs and products, demand. Built so far: `positioning`,
`spot_price` (the package, its tests and two output files; A37-A41; provisional, to be
redesigned by Max, shown as not built on the dashboard page, A120) and `futures` (finished:
Phases 1 to 5, from the contract table, loader and validation to the backtest and the Phase 5
assessments; A51-A107). The dashboard page v1 (A114-A119) reads
the futures and positioning output files and shows them; it is not an indicator.

## Layout

```
src/crude_dashboard/
  core/                      shared, indicator-agnostic code only
    output.py                IndicatorOutput: the standard output every indicator returns
    paths.py                 project, data/raw/<source>/ and data/processed/ locations
    config.py                TOML loading
    errors.py                DataError: blocking data problem, stop and report
    stats.py                 prior_stats: point-in-time percentile and z-score (A25)
    sources/
      eia_spot.py            EIA Brent spot file loader and its fixed layout (A30)
  indicators/
    positioning/             Brent COT positioning (spec: docs/brent_positioning_spec.md)
    spot_price/              EIA Brent spot price, daily (A37-A41); provisional, to be redesigned by Max, shown as not built on the dashboard page
    futures/                 ICE Brent futures from Bloomberg, daily (spec: docs/brent_futures_spec.md; A51-A107)
    inventory/               in progress (I steps): observed oil stocks, free public sources (spec: docs/inventory_spec.md; A126-A152)
      loader.py, validation.py  EIA WPSR readers and checks (I1.1, I1.1b)
      steo.py                EIA STEO reader, vintages and first-published values (I1.2)
      jodi.py                JODI reader, checks and regional coverage (I1.3)
      levels.py, build.py    level table and series list; build validates both sources first (I2.1)
      extremity.py           seasonal deviation, 1-period change, percentiles and z-scores (I2.2, I2.3)
      headline.py, wordscan.py  the weekly IndicatorOutput row; the direction-word scan of every output (I2.4)
  dashboard/                 page v1: reads output files only, recomputes nothing (A114-A119); inventory card and Details page (A152)
    config.toml              labels, stale days, flag bounds, note templates, detail sections
    model.py, page.py        cards, current/stale, header, "what changed", flag check, contradictions
    notes.py, detail.py      one-line notes, word scan, detail views
    render.py, build.py      HTML (display only) and the build command
tests/
  core/                      includes core/sources/
  indicators/positioning/
  indicators/spot_price/
  indicators/futures/
  dashboard/
  fixtures/                  small committed SYNTHETIC test files (always available; A155)
data/                        gitignored: not in version control
  raw/<source>/              read-only source files, one folder per source
  processed/                 derived outputs
docs/                        specs, architecture, assumptions; docs/demo/ the SYNTHETIC demo
                             pages (A157)
tools/                       public export (X4, A122, A154, A157): export_public.py, its
                             config and tables, build_demo.py; never exported; tests in
                             tests/tools/
```

## Rules

- `tools/` (public export X4; Max, 20 Nov 2026, A122; built 1 Dec 2026; narrowed by A157, 2 Dec 2026)
  holds the public export script (tools/export_public.py), its config (export_public.toml), its
  redaction and allowed-hits tables (filled in X5) and the demo page script (tools/build_demo.py).
  Its tests are in tests/tools/ (SYNTHETIC repos, plus a few that read this repo's HEAD and config;
  never exported). export_public.py imports nothing from `crude_dashboard`; build_demo.py imports
  nothing from it either and runs the dashboard test writers and the dashboard build only in a
  separate Python process (A157). Nothing in tools/ is ever exported: its tables quote the private
  figures they remove. The demo pages it writes go to docs/demo/, which is exported.
- Indicators may import `crude_dashboard.core` only, never each other.
  `tests/test_architecture.py` enforces this.
- One read-only file link between indicators (Max, 20 Nov 2026, A127): inventory component 5
  reads the futures output files data/processed/futures_rolled.csv and
  futures_rolled_spreads.csv as data. It imports no futures code, and no other indicator reads
  another indicator's files.
- The dashboard package imports `crude_dashboard.core` and itself only, never an
  indicator; core and the indicators never import it (A114, approved by Max 19 Nov 2026;
  enforced by the same test). It reads the output files in data/processed/ and never
  recomputes an indicator's numbers.
- Dashboard presentation (Max, 20 Nov 2026, A123-A124): index.html shows the title and build
  date, the card grid, "what changed", the differences panel, the data-dates table and the
  footer, in that order; the table's first column is headed "Indicator" and "File status"
  is capitalised. Styling is plain inline CSS in render.py (no external font, script
  or stylesheet): status, file status and flag as coloured labels, a large headline number,
  "Details" and "Back to the dashboard" as buttons, two columns with one below 700px. The
  index card shows the futures evidence as "none of 7 pre-registered tests supported" only
  when the reading is exactly "no evidence" and the items are exactly H1 to H7, each "not
  supported" (notes.evidence_summary);
  otherwise in full. The detail page's card always shows the full evidence and the
  rank-based comparison (contracts_note). Presentation changes no number and no file the
  page reads.
- Details pages (block h, Max, 21 Nov 2026, A140): each Details page shows, in this order, the
  reading in plain English, "How to read this", a key table, the list "In the top or bottom tenth
  of their last five years", one chart, then the dashboard card and every file section in config
  order, each in a closed <details> block whose title carries its count and whose file name links
  to the CSV (plain text when the file is missing), then the footer. index.html is unchanged:
  the Details-page CSS (layout.CSS) is added on Details pages only.
  - Code. layout.py draws HTML for any indicator and names none: collapsed, section_block,
    reading_block, howto_block, key_table_block, tenth_block, chart_block (inline SVG, no
    script, no external resource), detail_body. summary.py reads the facts on the card's as-of
    date: key tables (futures_key_table, positioning_key_table, inventory_key_table), tenth_list
    (generic, from config sources and groups), the readings (futures_reading, positioning_reading,
    inventory_reading, which also takes the page date) and chart (generic, from config). Wording lives in config.toml [summary] and [summary.<key>.*]; the word scan
    covers it (notes.scan_summaries), masking only indicator-written values.
  - Rules. Every figure is a cell of an existing file, formatted for display; nothing is filled
    or guessed: a missing file, row or value shows "not available" with a problem line, and a
    sentence that needs it reads its fixed missing text. Percentiles on these pages show two
    decimals, more when two would put a reading on 0.10 or 0.90 or across a band edge
    (summary.fmt_band; the index keeps notes.fmt_pct). A positioning "weeks ago" value is read
    from the weekly row of its base date and checked against now minus the change within 1e-9.
    Inventory (A152): a JODI row is used, in the reading and in the "latest" section (config
    usable_file), only when its inventory_levels.csv row has an available_from on or before the
    page date; a page dated before the download shows the regions as not available.
    The tenth list applies the page bounds as a label, not a flag (A116 note): groups come from a
    fixed config table, each group one line, at most ten lines with a count of the rest; a measure
    matching no group gets a "Not in a group" line, shown last; a measure repeated on the date is
    reported and left out of every count (Max accepted, A140). The chart draws the last window of
    rolling percentiles up to the as-of date (never later), blanks as gaps, and a problem line
    instead of the chart when the as-of value is missing, a date repeats, a value is outside 0 to
    1 or fewer than half the window has values; known-issue labels on the points in the window
    are noted under it; every year it covers is labelled.
  - Adding an indicator's Details page (as inventory did in I6.1, A152): first a built card for
    the indicator in model.py (build_cards makes real cards for futures, positioning and
    inventory; every other name in [page] placeholders gets a "not built" card with no as-of
    date, so its summaries would all read "not available"), with its previous-reading function
    in page.py and its name taken out of [page] placeholders. Then add its [[detail.<key>]] sections; add
    [summary.<key>.tenth] sources and groups and [summary.<key>.chart] (both generic); add
    [summary.<key>.key_table] and [summary.<key>.reading] templates with a key-table function
    and a reading function in summary.py, registered in build_summaries. layout.py and the
    Details-page code in render.py (detail_html) need no change; render.py's index-only code
    names futures, positioning and inventory and is part of the card work.
- Shared code lives in `core`: statistics (`core/stats.py`), errors (`core/errors.py`)
  and source loaders used by more than one indicator (`core/sources/`). Code moves to
  `core` only when a second indicator needs it, so `core` does not grow
  speculatively; until then it stays in its indicator.
- Every indicator returns `IndicatorOutput` (name, value, percentile,
  change_since_last_period, flag, source, as_of_date, available_from, frequency,
  status). `status` is `"ok"` or `"data missing"`; `frequency` is `"daily"` or
  `"weekly"` (checked by `IndicatorOutput`).
- `as_of_date` is the date the data describes; `available_from` is the first date it
  could have been acted on. Point-in-time calculations use `available_from`.
- Each indicator keeps its own config file next to its code.

## Shared conventions

Every indicator follows these. They were set while building positioning; the
assumption numbers (docs/assumptions.md) give the evidence and the original wording.

- **Point-in-time.** A value for date t uses only data whose `available_from` is on or
  before t. Each indicator states its own publication lag and how it derives
  `available_from` (positioning: A5). Calculations read earlier rows only, so a row's
  values never change when later data is added (A19, A25).
- **Blanks are never filled.** Missing or unparseable values stay blank; nothing is
  estimated, interpolated or forward-filled. A change with no exact base period is
  blank, never replaced by another horizon or a row offset (A12, A18, A19).
- **Status.** `"ok"` when the value exists, `"data missing"` when it does not. An empty
  `change_since_last_period` (no previous period) does not change the status (A21).
- **Percentile.** Mid-rank against prior values only, the current period excluded:
  (prior values below + 0.5 × prior values tied) / n, on 0–1. Values are rounded to
  10 decimals before comparing, so float noise cannot break a tie (A25).
- **z-score.** (value − mean of prior) / sample standard deviation (ddof = 1) of
  prior, computed two-pass on the window; blank when the rounded prior values are all
  equal. Blank current value → blank percentile and z-score (A25).
- **Windows.** Windows are defined in time, not value counts: expanding (all prior
  non-blank values, at least about 3 years) and rolling (exactly the last 5 years of
  non-blank prior values). In values: weekly data 156 and 260; daily data 756 and
  1,260 (252 trading days a year, an approximation). Below the minimum the result is
  blank. Expanding is the main percentile, except for the spot price level, whose
  main percentile is the rolling one (A40), the futures headline, whose percentile and
  flag use the rolling one (A91), and the positioning headline, whose IndicatorOutput
  percentile is the rolling-260 one (A109); tables always carry both (A39). Overlapping multi-period changes shrink the effective sample, so
  long-horizon percentiles are descriptive (A9, A25, A26, A27).
- **Flags and known issues.** `flag` holds descriptive labels only, no signals (A9).
  Known data issues are kept unchanged in the data and labelled, never removed. Label
  format: `<id> (<date>): <note>; affects <measures>`, several joined with ` | `. The
  label scope (which rows and which measures) is set in the indicator's config (A15,
  A22, A27). The positioning headline file keeps the label in its own known_issue column,
  because its flag is the unusual flag (A110).
- **Units.** Contract counts and contract changes are in contracts. Shares of OI are
  stored in percent (12.0, not 0.12), and their changes are in percentage points
  (A17). Every indicator states the unit of its `change_since_last_period`: spot
  price, a log change (A40); positioning, a difference in contracts (or in
  percentage points for shares of OI; the positioning headline states its unit in a
  change_unit column).
- **Integer types.** Contract counts and contract changes use pandas nullable `Int64`,
  so they stay exact and blanks stay `<NA>` (A18).
- **Raw files.** Files in data/raw/<source>/ are read-only. Each downloaded version is
  kept as a dated copy in an archive folder (e.g. data/raw/ice_cot_archive/) that the
  loaders never read; revisions are found by comparing versions (A6, A20, A29).
  Planned inventory folders (A128 item 9): eia_wpsr/, eia_wpsr_checks/, eia_steo/, jodi/,
  regions/, with eia_wpsr_archive/, eia_wpsr_checks_archive/ (issue index only, A131),
  eia_steo_archive/, jodi_archive/ and regions_archive/ (A143).
- **Shared code.** `prior_stats` (core/stats.py), `DataError` (core/errors.py) and the
  EIA Brent spot loader (core/sources/eia_spot.py, with the file layout as constants)
  live in `core`, with their tests, because positioning and the planned spot price
  indicator both need them. Each indicator's config gives only its own file paths.

### PROPOSED, not decided

- **PROPOSED: a `"stale"` status.** Compare the latest `available_from` with today's
  date and mark an indicator `"stale"` when it is older than its expected publication
  cycle allows. Open: the threshold per frequency, and whether `"stale"` replaces
  `"ok"` or sits beside it. Today only `"ok"` and `"data missing"` are allowed.
  Answered for the dashboard page only (A115): current/stale is a page field beside the
  IndicatorOutput status, not a new status, with 4 days (futures) and 8 days (positioning)
  after available_from; IndicatorOutput and core are unchanged.
- **PROPOSED: a direction signal per indicator** (bullish, bearish, neutral) for the
  future contradiction logic. Open: how each indicator would set it, and how it fits
  the current rule that flags are descriptive only (A9, and the positioning spec's
  "no signals").

## Data folders

| Folder | Use |
|---|---|
| `data/raw/ice_cot/` | ICE Futures Europe COT yearly CSVs (positioning) |
| `data/raw/ice_cot_archive/` | dated weekly download copies; never read by the loader |
| `data/processed/positioning_futonly_weekly.csv` | Phase 2 table, rebuilt by `python -m crude_dashboard.indicators.positioning.build` |
| `data/processed/positioning_futonly_percentiles.csv` | positioning Phase 3 point-in-time percentiles and z-scores, long format, expanding and rolling-260 (A25, A28), rebuilt by the same command |
| `data/processed/positioning_price_weekly.csv` | positioning Phase 4 weekly prices, entry dates and same-period and forward log returns (A31, A32), rebuilt by the same command |
| `data/processed/positioning_price_summary.csv` | positioning Phase 4 summary per analysis, measure and horizon: n, non-overlapping n, sign agreement, Spearman (A35), rebuilt by the same command |
| `data/processed/positioning_price_buckets.csv` | positioning Phase 4 forward and same-period returns by expanding-percentile bucket of the position change (A35), rebuilt by the same command |
| `data/processed/positioning_analogs_summary.csv`, `positioning_analogs_episodes.csv` | positioning Phase 5 analog episodes for the latest week (A42-A50), rebuilt by the same command |
| `data/processed/positioning_headline.csv` | positioning dashboard headline, one row for the latest week: the IndicatorOutput for managed-money net as % of OI with the rolling-260 percentile, both windows' percentiles and unusual flags, known_issue, "not tested for prediction" and the change unit (A109-A111), rebuilt by the same command |
| `data/processed/inventory_series.csv`, `inventory_levels.csv`, `inventory_extremity.csv`, `inventory_headline.csv` | inventory (I2.1-I2.4): the series list, every level with its available_from, the level, seasonal deviation and 1-period changes ranked in both windows, and the weekly headline row for US commercial crude (A147-A150); rebuilt by `PYTHONPATH=src python -m crude_dashboard.indicators.inventory.build`, which validates the WPSR and JODI files first and scans every output for direction words |
| `data/processed/dashboard/` | dashboard page v1: index.html, futures.html, positioning.html (A114-A119), inventory.html (A152), rebuilt by `PYTHONPATH=src python -m crude_dashboard.dashboard.build`; reads the other processed files only |
| `data/raw/price/` | EIA Brent spot, rbrted.xls (positioning Phase 4 outcomes; A30) |
| `data/raw/price_archive/` | dated copies of the price file, `rbrted_rel_<release date>.xls` for new downloads (A41); never read by the loader |
| `data/processed/spot_price_daily.csv`, `spot_price_percentiles.csv` | spot price tables, rebuilt by `python -m crude_dashboard.indicators.spot_price.build`; provisional, to be redesigned by Max, shown as not built on the dashboard page (not read by it) |
| `data/processed/futures_contracts.csv`, `futures_daily.csv`, `futures_validation_report.txt`, `futures_ranks.csv`, `futures_cm.csv`, `futures_rolled.csv`, `futures_rolled_spreads.csv`, `futures_fixed_returns.csv`, `futures_curve_shape.csv`, `futures_extremity.csv`, `futures_spread_momentum.csv`, `futures_curvature.csv`, `futures_price_momentum.csv`, `futures_headline.csv`, `futures_relative_value.csv`, `futures_bt_series.csv`, `futures_forward.csv`, `futures_backtest.csv`, `futures_backtest_report.txt`, `futures_assessments.csv`, `futures_dislocations.csv`, `futures_assessments_report.txt` | futures Phase 1 tables and report, the Phase 2 rank series M1-M12 (A69, A72), constant-maturity series (A68, A73) and trade returns (A67, A71, A74), and the Phase 3 curve shape, extremity and spread momentum, curvature, price momentum, relative value and the headline IndicatorOutput (A82, A83, A85-A87, A90, A92), and the Phase 4 rolled spreads and butterflies (A97) and forward values (A98) and the backtest results (A100) and plain-English report (A102), and the Phase 5 assessments, dislocations and report (A103-A107), rebuilt by `python -m crude_dashboard.indicators.futures.build`; the four Phase 4 files (`futures_bt_series.csv`, `futures_forward.csv`, `futures_backtest.csv`, `futures_backtest_report.txt`) are written only with `--rerun-backtest` and left untouched by an ordinary build, and the assessments always use A100's verdicts frozen in config.toml [prereg_run] (A139) |
| `data/raw/ice/` | 7 ICE daily PDFs, kept to validate the futures indicator (read by futures `ice_check.py`, P2.1, A72); not used by positioning, not touched (A10) |
| `data/raw/investing/` | empty; used by no indicator, not touched (A10) |
| `data/raw/bloomberg/`, `data/raw/bloomberg_archive/` | futures: the current Bloomberg pull (one workbook, `bloomberg_futures_asof_YYYY-MM-DD.xlsx`) plus `contract_tickers.csv`, and identical dated copies of each pull (folders and naming: docs/brent_futures_spec.md, Data). The loader requires an identical archive copy (SHA-256 checked) but never reads data from it (config.toml `archive_dir`) |

`data/` is gitignored, so tests that need it skip when it is absent. Tests that must
always run use `tests/fixtures/`.

## Running tests

```
python -m pytest
```

`pyproject.toml` puts `src/` on the pytest path; no install step is needed.
