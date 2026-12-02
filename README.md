# Crude oil dashboard

A modular Brent oil-market dashboard: independent indicators, each answering one question about
the market, set side by side on one static page that flags changes, contradictions between
indicators and the evidence against a reading. It is built with an evidence discipline: every
hypothesis is written down before it is tested, and a result that does not hold is reported as such.

This is a public snapshot of a private working repository. It holds the code, the tests and the
design record; it holds no market data. A demo page built from invented data is in docs/demo/
(open docs/demo/index.html in a browser after cloning).

## Evidence discipline

- **Hypotheses before results.** The futures indicator's seven trading hypotheses (H1-H7) and
  every decision of their backtest (D1-D14: series, horizon, costs, statistics, the evidence rule)
  were fixed and recorded before any result was computed (docs/assumptions.md, A81, A91, A95).
  None passed. The dashboard says so: its directional reading is "no evidence".
- **No look-ahead.** A figure for day t uses only data public at t, with each source's
  publication lag. Every percentile ranks a value against earlier values only, and the time series
  are checked by truncate-and-recompute tests: the history up to t, rebuilt from data cut at t,
  must be identical.
- **Nothing filled in.** Missing data stays blank and labelled; it is never estimated or carried
  forward. Known data problems stay in the data, labelled, and a known problem that stops
  matching the data stops the build.
- **Independent review.** Every step is checked by a separate reviewer agent that recomputes the
  key figures with its own code before the step is committed (.claude/agents/reviewer.md).
- **The page says what has not been shown.** Its footer states that no signal on it has been shown
  to predict price, and that flags are labels, not alerts.

## The indicators

| Indicator | Status |
|---|---|
| Futures curve (Brent, rank-based M1-M12) | Built: curve shape, extremity, momentum, curvature, relative value, a pre-registered backtest (no hypothesis supported), curve-state and dislocation readings |
| Positioning and flows (ICE COT, managed money) | Built: levels, changes, percentiles, analog episodes, descriptive outcomes |
| Inventory (EIA weekly, JODI monthly) | In progress: levels, seasonal deviation and unusual builds or draws built; trajectory, divergence and context not built (the page marks them "not built") |
| Spot price | Provisional, left out of this copy |
| Options, production, refinery runs and products, demand | Not built |

The dashboard page is static HTML written by a build command (src/crude_dashboard/dashboard/).

## Running it with your own data

Python 3.11 and the packages in requirements.txt. Data goes in a `data/` folder at the repository
root (not part of this copy):

- **Positioning:** ICE Futures Europe's Commitments of Traders annual files (`COTHist<year>.csv`,
  from ICE's Commitments of Traders page) in `data/raw/ice_cot/`; the EIA Brent spot daily file
  (`rbrted.xls`, from EIA's spot prices page) in `data/raw/price/`.
- **Inventory:** EIA's Weekly Petroleum Status Report series files and issue index, and JODI's
  oil database files; folders, names and checks are in docs/inventory_spec.md.
- **Futures:** a Bloomberg Excel pull in the workbook layout of docs/brent_futures_spec.md.
  Without Bloomberg the futures card shows "not available".

Build each indicator, then the page (from the repository root):

    PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
    PYTHONPATH=src python -m crude_dashboard.indicators.positioning.build
    PYTHONPATH=src python -m crude_dashboard.indicators.inventory.build
    PYTHONPATH=src python -m crude_dashboard.dashboard.build

Tests: `python -m pytest -q`. They need no data: the tests that read real data are kept in the
private repository.

## The page

A header with each indicator's data date and whether it is current or stale; a "what changed"
strip; one card per indicator with its headline figure, percentile, flag, change, a plain-English
note and its evidence status, and "not built" placeholders; a panel of differences between
indicators that lists them and never turns them into a direction; and a footer saying what has
not been shown. Each built indicator has a Details page with its key table, the readings that are
in the top or bottom tenth of their history, a chart and the files behind it.

## Data sources

Source: U.S. Energy Information Administration (the Weekly Petroleum Status Report series, the
Short-Term Energy Outlook and the Brent spot price file used by the inventory and positioning
indicators). ICE Futures Europe's Commitments of Traders reports, JODI's oil database and a
Bloomberg terminal are the other sources; this copy holds none of their files, and the docs quote
only some percentages, statistics and a few figures derived from them. No Bloomberg data is
included: no Bloomberg price, spread, volume or open-interest figure appears here, only percentages,
test statistics, counts and contract dates derived from them.

## Built with Claude Code

Max Day decided every design choice and assumption; each is recorded with its evidence in
docs/assumptions.md. Claude Code wrote the code and the tests and ran the reviews, under the rules
in CLAUDE.md: tests first, one reviewed step at a time, no data invented.

## Limitations

- The futures data come from a Bloomberg terminal (access ends June 2027).
- No hypothesis was supported, so there is no trading signal.
- Past ICE exchange closures are inferred from the data, not confirmed by ICE.
- The publication time of the futures settlement data is not verified; an interim rule is used (A57).
- Spot price is provisional and left out of this copy; four other indicators are not built.

## Licence

Licence: MIT (see LICENSE).

This README is updated with each new indicator.
