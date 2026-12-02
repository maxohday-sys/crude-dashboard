# Brent Positioning & Flows: spec

Independent module `brent_positioning`, code in `src/crude_dashboard/indicators/positioning/`. No dependency on any other indicator (see docs/architecture.md). Descriptive and conditional-historical only; no price forecasts, no combined score yet. Decisions and their reasons are recorded in docs/assumptions.md.

## Data (verified)
- Source: ICE Futures Europe COT yearly CSVs in data/raw/ice_cot/ (2011 to date). ICE only: no CFTC data (Max, 18 Nov 2026, A112). Raw files are read-only. Files are accepted as final (assumptions A6): values as first published, before the first archived copy, are not available. Revisions to the current-year file between two saved downloads are detected by the revision-check script (indicators/positioning/check_revisions.py), run at each refresh: it compares the archived previous copy with the new file on every mapped position field of the Brent FutOnly and Combined rows, for weeks in both files (A29, A108; Max, 19 Nov 2026, A113). Revisions to older yearly files, which are not downloaded again, or between downloads that were not saved, are not detected.
- Market filter (column Market_and_Exchange_Names):
  - FutOnly (base series): "ICE Brent Crude Futures - ICE Futures Europe", FutOnly_or_Combined == "FutOnly", all dates.
  - Combined (cross-check series): "ICE Brent Crude Futures - ICE Futures Europe" up to and including 2013-03-05, then "ICE Brent Crude Futures and Options - ICE Futures Europe" from 2013-03-12; FutOnly_or_Combined == "Combined". The spliced series must have one row per as-of date with no overlap and no gap. Report row counts by (market name, FutOnly_or_Combined) per file.
  - Combined problems produce warnings only; they never block FutOnly.
- Date: use As_of_Date_In_Form_YYMMDD (110104 = 2011-01-04). Cross-check against As_of_Date_Form_MM/DD/YYYY, which is month-first and not always zero-padded (e.g. 10/6/2026). They must agree; fail if not.
- Publication lag: positions are as of Tuesday, public Friday 18:30 London. available_from = the Monday after the first Friday strictly after the as-of date, plus a configurable extra lag (default 0 days). The files contain no release dates (assumptions A5). All tests use this lag.
- Continuity: one row per ISO week, no missing ISO weeks between the first and last row. The as-of date is a Tuesday, or that ISO week's Monday only for the known holiday dates 2012-12-24, 2012-12-31, 2018-12-24, 2018-12-31. Anything else fails. Record per-year row counts.
- Use only the *_All columns. Columns are mapped in `config.toml` (TOML). Each field has an ordered list of accepted names; per file exactly one candidate must be present, else fail. The matched column must sit at the same index as that field's column in the 2011 header. Report the matched names per year. Known rename: from 2021 the swap short/spread columns lose their double underscore ("Swap__Positions_Short_All" → "Swap_Positions_Short_All").
  Fields: Open_Interest_All; Prod_Merc_Positions_Long_All / Short_All; Swap_Positions_Long_All, Swap(_)_Positions_Short_All, Swap(_)_Positions_Spread_All; M_Money_Positions_Long_All / Short_All / Spread_All; Other_Rept_Positions_Long_All / Short_All / Spread_All; NonRept_Positions_Long_All / Short_All.
- Layout: column count must equal the 2011 header, or exceed it by exactly one trailing column with an empty name (COTHist2018.csv). That column is never read (assumptions A3).
- Verified against ICE: the Combined row for 2011-09-06 in the real file equals ICE's PDF in all 14 position fields (the figures are pinned in the private suite only, Max, 1 Dec 2026, A155). Checked by a real-data test on data/raw/ice_cot/COTHist2011.csv (tests/indicators/positioning/test_real_data.py), in the private suite only. The committed fixture tests/fixtures/ice_cot/COTHist2011.csv is SYNTHETIC since X3b (A155): ICE's 2011 header and layout fields with invented position figures (FutOnly identity exact; Combined long side exact, short side off by 1, as in the real row).
- Identity: longs + all spreading = OI and shorts + all spreading = OI.
  - FutOnly: must hold exactly on every row; fail otherwise.
  - Combined: report the full deviation distribution. |deviation| ≤ 3 contracts passes (empirical tolerance, assumptions A4); larger deviations warn.
- FutOnly vs Combined: identity and fixture checks only, plus an informational correlation of weekly managed-money net changes. No pass/fail threshold.
- Net = long - short (spreading excluded, reported separately). % of OI = position / Open_Interest_All, stored in percent (12.0, not 0.12; changes in percentage points, A17). Primary category: managed money; also report the others.
- Never fill missing values. Check column layout consistency across all years first.

## Price (outcomes only, later phases)
EIA Brent spot series, data/raw/price/rbrted.xls (supplied; used as outcomes from Phase 4, A30-A36). Not needed for Phases 0 and 1.

## Phases (stop after each and report)
0. Survey repo and report; change nothing.
1. Loader and validation: config, fixture test, identity test, date test, layout test, per-year row counts.
2. Components 1 and 2: levels, % of OI, and 1/2/3/4/8/13/26/52-week changes. Data only.
3. Component 3: point-in-time percentiles and Z-scores for levels and changes (expanding windows).
4. Component 4: price vs position changes over 4/8/13/26 weeks, descriptive and overlap-aware.
5. Component 5: analog episodes with a stated similarity method, one observation per episode, minimum 8 episodes or output "insufficient evidence"; report n, median, mean, % positive, quartiles, 1/3/6-month returns.
6. Walk-forward backtest (deferred by Max, 18 Nov 2026, A112): trajectory vs simple percentiles, signal tradeable from Monday, Newey-West or block bootstrap, multiple-testing correction, sign estimated not assumed, hypotheses listed first.

## Output (every component)
Standard `IndicatorOutput` (core): name, value, percentile, change_since_last_period, flag, source, as_of_date, available_from, frequency ("weekly"), status ("ok" or "data missing"). Defaults for later phases:
- Report both as_of_date and available_from.
- source = "ICE Futures Europe COT, Brent, FutOnly, Managed Money" (category part changes for other categories).
- change_since_last_period = difference from the previous available row, regardless of the gap length (holiday weeks are 6 or 8 days).
- percentile: expanding window with a 156-week minimum (primary); 260-week rolling window (secondary). Fewer than 156 prior weeks → no percentile. Exception (Max, 18 Nov 2026, A109): the dashboard headline (data/processed/positioning_headline.csv, managed-money net as % of OI) reports the rolling-260 percentile as `percentile`, with the expanding one alongside; each column names its window.
- flag: descriptive labels only, no signals. The headline's flag is "low" at or below 0.10 and "high" at or above 0.90 on the rolling-260 percentile (the futures bounds, inclusive), the expanding flag alongside; known-issue labels move to its own known_issue column there (A110). The headline states "not tested for prediction" and no output makes a direction claim (A111).
