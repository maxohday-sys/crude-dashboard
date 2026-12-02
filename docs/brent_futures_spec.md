# Brent futures indicator: spec (draft, 28 Oct 2026)

## Purpose and scope
- Indicator 3 of 8 (futures): individual ICE Brent futures contracts turned into curve indicators with statistically tested signals.
- Modular: imports core only, never another indicator. Output follows IndicatorOutput (frequency "daily").
- Excluded (separate indicators): positioning, inventories, options, production, refining, demand, other fundamentals.
- The sign of every signal is estimated by the backtest, never assumed (steep backwardation could be bullish or bearish).

## Data
- Source: Bloomberg via Excel (BDH for history, BDP for static fields). Access until June 2027, so raw files must be saved locally.
- Fields: PX_LAST (equals ICE settlement, verified for COZ6), OPEN_INT (matches ICE), PX_VOLUME (consistent proxy, below ICE's report total; label it a proxy), LAST_TRADEABLE_DT.
- Dates inside Excel formulas are text, e.g. "20250801". Tickers use two-digit years, e.g. "COF20 Comdty".
- Ticker range (decided 28 Oct, widened after Phase 0): COF12 to COZ28, 204 tickers (17 years x 12 months). This gives a full 12-month curve (M1 to M12) from 16 November 2011 (when Jan12 becomes the front month) to 29 November 2027 under A69 (a contract has no rank on its own last trading day, so on 30 November 2027, Jan28's last trading day, the twelfth month, Jan29, is outside the table; A61 amended, approved by Max). The start is the day after Dec11 expired. Dec11 is not in the table; its expiry, 15 Nov 2011, was first derived from ICE's old 15-day rule (see Expiry rule) and then confirmed in Bloomberg on 29 Oct 2026 (=BDP("COZ11 Comdty","LAST_TRADEABLE_DT") returned 15/11/2011). The end is derived from the current rule, not checked in Bloomberg. The range must be extended forward as time passes; the module must report when the latest ticker no longer covers M12.
- Contract table: ticker, delivery month, LAST_TRADEABLE_DT via =BDP(A2&" Comdty","LAST_TRADEABLE_DT"). Spot-check at least four expiries against the ICE expiry rule for their era (see Expiry rule) and the exchange holiday calendar. Do not assume the rule; verify it.
- Expiry rule (found in the 28 Oct pull; source: ICE announcement, Dec 2013). Contracts up to Feb 2016 delivery follow ICE's old 15-day rule: trading ends on the business day before the 15th day prior to the first day of the delivery month (if that 15th day is not a London banking day, the business day before the banking day preceding it). Examples: COF12 15 Dec 2011, COG16 14 Jan 2016. From Mar 2016 delivery: the last business day of the second month before delivery (COH16 29 Jan 2016). The weekday cross-check must therefore be era-aware.
- History per contract (decided after Phase 0): 16 months, from 16 months before the last trading date to the last trading date (to today for live contracts): price, volume, open interest. 14 months was not enough: a 60-day change on the contract that is M12 needs a price up to about 14.8 months before its expiry (derived from the weekday expiry rule).
- Files: data/raw/bloomberg/ holds the current pull; an identical dated copy goes in data/raw/bloomberg_archive/, named bloomberg_futures_asof_YYYY-MM-DD.xlsx. Raw data is gitignored. Bloomberg access ends June 2027, so every pull is archived.
- Pull procedure for future refreshes (written in Phase 1; see the next section).

## Pull procedure (refresh)
1. Pick the end date: the last fully settled ICE trading day (never today; the 28 Oct pull excluded 29 Oct on purpose). Put it in contract_tickers F1 as a true date.
2. Ticker range: the Phase 1 report's Coverage line gives the last date with a full M1 to M12 and the next ticker to add. When that date is within 90 days of the end date, extend the table forward (one row per new ticker: ticker, delivery_month YYYY-MM, =BDP(A2&" Comdty","LAST_TRADEABLE_DT") frozen as text dd/mm/yyyy), add a matching Pull block, and update last_ticker in config.toml and data/raw/bloomberg/contract_tickers.csv. Check new expiries against ICE's expiry page.
3. Histories: one BDH block per ticker, from 16 months before its expiry to the earlier of its expiry and the end date; a block whose window starts after the end date stays empty (headers only).
4. Freeze all values (Paste Special values), save as bloomberg_futures_asof_YYYY-MM-DD.xlsx with the end date, replace the file in data/raw/bloomberg/ (only one pull there) and put an identical copy in data/raw/bloomberg_archive/. Record the SHA-256.
5. Run the futures build. It stops on any layout problem, missing trading day, blank price on a trading day, unlisted closure or changed known issue. Update the ICE closure list (replace PROVISIONAL dates once ICE publishes) before the end date passes the calendar's coverage end.
6. Compare the overlap with the previous archived pull and report any revised values: `PYTHONPATH=src python -m crude_dashboard.indicators.futures.compare_pulls OLD_FILE NEW_FILE` (OLD_FILE the previous pull in data/raw/bloomberg_archive/, NEW_FILE the new pull in data/raw/bloomberg/). It exits with an error on any changed value, value turned blank, changed expiry or missing old row; added rows and blanks that filled in are listed only (exit 0). Exit 2 means a file could not be read or the arguments are in the wrong order (A64-A66).

## Bloomberg pull of 28 Oct 2026
- File: data/raw/bloomberg/bloomberg_futures_asof_2026-10-28.xlsx, identical copy in data/raw/bloomberg_archive/. SHA-256 4b4b0ce107dac1d08c70be558d303b1df99b99a176f4ee64fb7fc35cb3abd8dd. Pulled 29 Oct 2026 on a Bloomberg Terminal; all values frozen (no formulas). Facts below were reported by Max and checked against the file in Phase 1 (29 Oct 2026); counts corrected where they differed.
- Sheet contract_tickers: columns ticker, delivery_month (text YYYY-MM), last_tradeable_dt (TEXT in dd/mm/yyyy, not true dates; from BDP LAST_TRADEABLE_DT) for 204 tickers COF12 to COZ28; pull_end_date in F1 (28/10/2026, a true date).
- Sheet Pull: 204 blocks of 4 columns in ticker order. Row 1: the ticker repeated across the block's 4 cells; row 2: headers Date, PX_LAST, PX_VOLUME, OPEN_INT; data from row 3 down; each block ends on its own last row. Blocks 1 to 195 (COF12 to COH28) are filled; blocks 196 to 204 (COJ28 to COZ28) are empty by design, because their 16-month window starts after the end date; they fill in as time passes. Each block runs from 16 months before that contract's expiry to its expiry or 28 Oct 2026, whichever is earlier. 64,776 data rows.
- Missing values are the text "#N/A N/A" and are blank, never filled: 19 PX_LAST (15 on 26 Dec 2011, 4 on 2 Jan 2017: rows present with no price on closed days; dropped); 151 PX_VOLUME gaps on priced rows (170 cells in all, 19 of them on the no-price rows; mostly far-dated contracts); 22 OPEN_INT gaps (14 on 26 Dec 2013, 7 on contracts' expiry days, 1 on COF12 27 Aug 2010). The earlier figures (135 volume, about 17 open interest) came from the first batch only. After the closure rows are dropped, the daily table keeps 123 volume and 22 open interest blanks.
- 304 rows repeat the previous row's PX_LAST (at most 7 in one block, COX19); 28 of them are the carried closure rows. After those are dropped, 276 kept rows repeat the previous kept row's price; Phase 1 flags them and does not remove them.
- Amended 17 Nov 2026 by A70 (approved by Max): Bloomberg's expiry, 28 Nov 2025, becomes COF26's last usable day; the build change is the first part of P2.1 (confirmed by Max, A71). The missing price stays blank and flagged. The original record follows.
- Unresolved: COF26 has Bloomberg expiry 28 Nov 2025 (LAST_TRADEABLE_DT 28/11/2025) but its data ends 27 Nov 2025 (the day after US Thanksgiving). Checked 29 Oct 2026: =BDH("COF26 Comdty","PX_LAST,PX_VOLUME,OPEN_INT","20251126","20251201") returned rows only for 26 Nov 2025 and 27 Nov 2025 (price, volume and open interest on both; figures removed in the public copy), nothing for 28 Nov or 1 Dec. Either Bloomberg lacks the final settlement or the contract effectively ended 27 Nov. ICE's expiry page (checked 29 Oct 2026) lists Dec26 onward only, so it cannot settle it; 15 other contracts have prices on 28 Nov 2025, so the exchange was open. Until resolved: treat 27 Nov 2025 as COF26's last usable day, flag the mismatch in Phase 1 validation, (done: known issue COF26_final_settlement).
- 29 Oct 2026 excluded on purpose (live price, part-day volume). At 11:07 on 29 Oct, Bloomberg's latest OPEN_INT was 27 Oct (28 and 29 Oct showed #N/A), consistent with open interest published a business day late (one observation).
- BDH left most non-trading days out (25 Dec 2025 absent), but not all: 26 Dec 2011 and 2 Jan 2017 (4 contracts) appear as rows with no price, and on 2 Jan 2017 (12 contracts) and 2 Jan 2023 (all 16) Bloomberg carried the previous day's price with a blank volume. Phase 1 treats all three dates as exchange closures and drops those 47 rows (inferred from data; not confirmed by ICE).
- No zero or negative values anywhere.
- Checks: the COZ26 block matched a separate trial pull for every date from 30 Jun 2025 to 28 Oct 2026; 16, 19 and 20 Oct 2026 matched ICE (price, volume, open interest). Checked independently from the file with openpyxl: header tickers match the contract table, dates strictly increasing, no weekend dates, first and last dates consistent with expiry.
- Never use a continuous series (CO1/CO2 Comdty are used only as an external check of M1/M2, A69). Never fabricate or forward-fill. Missing data stops the build and is reported. Synthetic data only in unit tests, clearly labelled.

## Bloomberg pull of 19 Nov 2026
- File: data/raw/bloomberg/bloomberg_futures_asof_2026-11-19.xlsx, identical copy in data/raw/bloomberg_archive/. SHA-256 f8c1824e82e6dfbec9806c56789010cebeea48b7318f3c2d23438eb07994dc8f. pull_end_date in F1: 19 Nov 2026. Same layout and 204 tickers as the 28 Oct pull (section above). Max took it at the terminal in the evening session of 20 Nov 2026; the exact time was not recorded (the file is dated 20 Nov 2026 19:49; A136). Checked in C2 (20 Nov 2026) with the loader and independently with openpyxl.
- 65,034 data rows: the 28 Oct pull's 64,776 rows, every value unchanged (compare_pulls, exit 0: 0 changed, 0 missing, 0 blanks filled, no expiry changes), plus 258 rows from 29 Oct to 19 Nov 2026. Blocks 1 to 196 (COF12 to COJ28) are filled; COJ28 has its first 16 rows (window from 29 Oct 2026, A58); blocks 197 to 204 (COK28 to COZ28) are empty by design.
- Blanks unchanged: 19 PX_LAST, 170 PX_VOLUME, 22 OPEN_INT cells; the 47 closure rows dropped as before; 64,987 rows kept; 276 kept rows repeat the previous price. All 16 rows dated 19 Nov 2026 carry price, volume and open interest.
- Rank-based M1-M12 on 3,874 ICE trading days (16 Nov 2011 to 19 Nov 2026). M1-M12 equal the ICE settlements in all 14 saved ICE reports (12-20 Oct and 11-19 Nov 2026; 168 of 168). The 28 Oct 2026 pull stays in the archive as the old pull (A123 answer 3).

## Timing (no look-ahead)
- Open interest is public a business day late: lag it by one business day (consistent with Bloomberg on 29 Oct 2026, one observation; see the 28 Oct pull).
- Publication timing of PX_LAST and PX_VOLUME is unverified. Until verified, a signal computed from day t settlement may be traded from day t+1 only.
- Every statistic at date t uses only data available at t. Truncating the data at t and recomputing must give identical signals to the full run (acceptance test).

## Phases (one at a time, tests first, stop for review after each)
0. Survey: read the repo, core and tests; report what exists (any roll or curve code) and what will be reused; do not build a second roll engine. Decide with me whether 14 months per contract is enough. Done 28 Oct 2026: no roll or curve code exists; see Decided.
1. Contract table, loader and validation: parse the Bloomberg workbook, check headers, dates, duplicates, expiry rule, gaps (report, never fill).
2. Curve construction: (a) rank-based series M1 to M12; (b) constant-maturity series interpolated by days to expiry. Test that no artificial jump appears at roll dates. Trade returns use a rolled position with an explicit roll rule (decided 17 Nov 2026; see Decided, Phase 2 decisions).
3. Six signal groups (design decided 17 Nov 2026; see Decided, Phase 3 design): (1) curve shape: M1-M2, M1-M3, M1-M6, M1-M12, M3-M6, M6-M12, near minus far in $/bbl (A74); (2) extremity: percentiles and z-scores of each spread; (3) momentum: 5, 20 and 60-day changes in spreads; (4) curvature: adjacent butterflies such as M1 - 2xM2 + M3, flag unusual ones; (5) relative value: regression of one spread on its neighbouring spread, residual z-scores (no PCA; A78); (6) outright and relative price momentum: 5, 20 and 60-day returns for M1, M3, M6, M12, front vs back repricing.
4. Backtest: forward returns at 1, 5, 10, 20, 40 and 60 trading days in outright Brent and the relevant spreads. Overlapping returns require Newey-West errors or a block bootstrap, and non-overlapping n is reported. Multiple-testing correction (Holm or false-discovery rate) with hypotheses stated in advance. Costs: net as well as gross. Sub-periods: to be set in Phase 1 once the data is loaded. Under 8 non-overlapping observations: "insufficient evidence". Decisions D1-D14 made 18 Nov 2026 (see Decided, Phase 4 decisions; A95).
5. Assessments: directional (bullish / neutral / bearish; only validated signals feed it; if none pass, the output says "no evidence"), curve state (tightening / neutral / loosening; a state reading, no predictive proof needed), relative value (specific spread or butterfly opportunities, with liquidity filters: minimum open interest and volume, and a flag for unchanged or stale back-month settlements).

## Conventions
- Percentiles and z-scores follow the shared conventions in docs/architecture.md (mid-rank, current observation excluded, daily time-based windows: 756-day expanding as primary, 1,260-day rolling).
- New assumptions are numbered in docs/assumptions.md (the next free number is after the last entry there).
- Each indicator states the unit of its changes.

## Acceptance tests
- Truncate-and-recompute identity (no look-ahead).
- M1/M2 matches the ICE PDFs in data/raw/ice on at least three dates away from expiry days (the P2.1 gate, A71). M1/M2 against Bloomberg CO1/CO2 was a terminal-only task (A71), done 20 Nov 2026 (A134): equal on every ICE trading day except the 180 last trading days, the expected difference of A69; 28 Nov 2025 is COF26's last trading day under A70, decided by Max 21 Nov 2026 (A134).
- No jump at roll dates in the constant-maturity series.
- Expiry dates match the rule for the four spot-checked contracts.

## Decided (28 Oct 2026, after Phase 0)
- Ticker range COF12 to COZ28 (204 tickers); 16 months of history per contract (see Data).
- Expiries: Bloomberg's LAST_TRADEABLE_DT is the source of truth. The rule is a cross-check only and must be era-aware (old 15-day rule up to Feb 2016 delivery, last business day of the second month before delivery from Mar 2016); a mismatch is flagged and reported.
- Interim timing: a signal from day t settlement is traded from t+1; open interest is lagged one business day. OPEN_INT dates were already verified against ICE for 16, 19 and 20 Oct (COZ6); only its availability lag is unknown.
- BDH must leave non-trading days blank, never carry the previous value. Checked in the 28 Oct pull: BDH did so on most closures, but carried the previous price on 2 Jan 2017 (12 rows) and 2 Jan 2023 (16 rows). Those rows and the no-price holiday rows are dropped, never filled; Phase 1 stops if any other date shows every row carried.
- No stale-price field from Bloomberg. Instead the module flags unchanged settlements (same price as the previous kept row; 276 such rows in the 28 Oct pull after the carried closure rows are dropped).
- Workbook layout: as in the 28 Oct pull (see that section); Phase 1 checks it strictly.
- The pull is staged: first the expiry table for all 204 tickers, then the histories, newest contracts first. Done 28 Oct (pulled 29 Oct).

## Decided (17 Nov 2026): Phase 2 decisions (P2.0; A67-A70)
- Roll rule (A67): trade returns come from a rolled position. Each day's return is computed inside one contract and the days are chained; prices are never spliced across contracts. Rolled outright series for every rank M1 to M12. All ranks move to the next contract on the same day, 5 ICE trading days before the expiring contract's last trading day (N = 5). Returns are log returns in percent, 100 x ln(exit / entry), as in positioning (A71); the roll is at the close, keyed to the rank-M1 contract; spreads are fixed pairs between rolls (A67, confirmed by Max, A71). N = 2 and N = 10 are reported as sensitivity only, never used to choose N. One fixed contract per horizon is a cross-check where the horizon allows it (horizons 1, 5, 10, 20, 40 and 60 ICE trading days; A67, confirmed by Max, A71).
- Constant maturity (A68): linear in price, calendar days to expiry (to the contract's Bloomberg last trading day), tenors 35, 61, 91, 182, 273 and 300 days, none above 300. A tenor that cannot be bracketed by two contracts is blank, never extrapolated. No-jump test: an exact bound, no tuned threshold. The bracketing pair (adjacent ranked contracts, d_a <= T < d_b) and the exact two-term form of the bound are in A68 (confirmed by Max, A71).
- Rank-based M1 to M12 (A69): a contract is not M1 (or any rank) on its own last trading day; on that day M1 is the next contract. This differs from the usual vendor convention, on purpose: a signal on day t is acted on from the next trading day (A57), when the expiring contract no longer exists.
- Rank-based series built (P2.1, A72): data/processed/futures_ranks.csv, M1-M12 on every ICE trading day from 16 Nov 2011; M1/M2 match the ICE PDFs on all 7 dates.
- Constant-maturity series built (P2.2, A73): data/processed/futures_cm.csv, six tenors, no blank on the 28 Oct pull; the no-jump identity holds on every pair change.
- Trade returns built (P2.3, A74): rolled M1-M12 at N = 5 (N = 2 and 10 as sensitivity), rolled spreads and the fixed-contract cross-check, log returns in percent. Spreads are near minus far in $/bbl for M1-M2, M1-M3, M1-M6, M1-M12, M3-M6 and M6-M12 (decided by Max, A74).
- COF26 (A70, changes A59; approved by Max): Bloomberg's expiry, 28 Nov 2025, is used. The missing 28 Nov price stays blank and flagged, never filled; no row is created. With A69, COF26 is M1 to 27 Nov and COG26 is M1 on 28 Nov, so no rank-based value is blank. Option "leave 28 Nov out of the curve" was rejected.

## Decided (17 Nov 2026): Phase 3 design (A75-A81)
- Series (A75): curve shape, extremity, curvature and relative value use the rank-based M1-M12; spread momentum and price momentum use the rolled series (A67, A74), so a change never jumps at expiry.
- Extremity (A76): spreads shown in $/bbl, near minus far (A74); percentiles and z-scores on the spread as a percentage of M1, shared conventions (prior values only, mid-rank, 756 expanding / 1,260 rolling).
- Curvature (A77): M1 - 2 x M2 + M3, M5 - 2 x M6 + M7, M10 - 2 x M11 + M12; unusual = percentile <= 0.10 or >= 0.90 (no shared flag rule exists in docs/architecture.md).
- Relative value (A78): one spread regressed on its neighbouring spread, fitted on prior data only (expanding), residual z-score, flag at |z| > 2; no PCA. Pairs proposed in A78 and accepted by Max (A91).
- Price momentum (A79): rolled log returns in percent over 5, 20 and 60 ICE trading days for M1, M3, M6, M12; front vs back repricing = rolled M1 minus rolled M12 log return over the same window.
- Headline (A80, A88): the rank-based M1-M6 spread in $/bbl; change over 5 ICE trading days in $/bbl on the rolled M1-M6 (decided by Max, A88), with a note that around a roll it differs from today's value minus the value 5 days ago.
- Hypotheses (A81): one line per signal; H1-H7 confirmed by Max (A91), with his horizon, window and evidence-rule additions accepted as built (A94).
- Curve shape built (P3.1, A82): data/processed/futures_curve_shape.csv.
- Extremity built (P3.2, A83): data/processed/futures_extremity.csv.
- Front relative-value pair diagnostic only, off the dashboard flags (decided by Max, A93).
- Relative value built (P3.7, A92): data/processed/futures_relative_value.csv; matching butterflies for the middle and back pairs (report only) accepted as built (A92, A94).
- Headline built (P3.6, A90): data/processed/futures_headline.csv; rolling percentile, a high/low flag on it, and the notes in the file and report (decided by Max, A91).
- Price momentum built (P3.5, A87): data/processed/futures_price_momentum.csv; N = 5 only and its percentiles confirmed by Max (A88).
- Curvature built (P3.4, A86): data/processed/futures_curvature.csv; percentiles on % of M1 (decided, A88); a flag per window, the rolling one is the dashboard flag (decided by Max, A88; A89).
- Spread momentum (A84, decided by Max): N = 5 only; the change also scaled by the M1 price on the window's first day; percentiles and z-scores as extremity. Built (P3.3, A85): data/processed/futures_spread_momentum.csv.

## Decided (18 Nov 2026): Phase 4 decisions (A95)
- Hypotheses: H1-H7 as defined in A81 and A91 (D3), one primary series each, a family of 7 (D2); other series secondary, outside the family. Primary horizon 20 ICE trading days; 1, 5, 10, 40 and 60 days for context only (A91).
- Sign (D1): the predicted direction is stated in advance; an opposite-sign effect is reported as "opposite to prediction, not supported", never a pass.
- Timing (D11): entry at the t+1 settlement, on the rolled series (N = 5). Units (D4): spreads and butterflies scaled by the M1 price at the window start, $/bbl alongside.
- Sub-periods: each hypothesis split at its own middle day, the date recorded (D5); plus the sample without March to June 2020. A62 candidates reported only, never used to choose.
- Multiple testing (D6): block permutation of h-day blocks, 10,000 draws, threshold the 99.29th percentile (1 - 0.05/7) of the absolute shuffled statistic; a departure from the spec's Holm or false-discovery rate, stricter than Holm, because p-values are ruled out (A91).
- Costs (D7): one tick ($0.01/bbl) per side per leg, half and two ticks as sensitivity; exchange fee an empty input, reported as not included, unconfirmed. Continuous hypotheses use the one-lot rule (D13).
- Newey-West via statsmodels==0.14.0 (D9). Unchanged settlements kept, a version without them as sensitivity (D12). H2 and H3 both reported, nothing resolved (D10). Phase 5 conflicts flagged only (D14).
- Reruns (A138, A139; Max, 21 Nov 2026): A100 (28 Oct 2026 pull) is the pre-registered result; its seven verdicts are frozen in config.toml [prereg_run]. The backtest reruns only with `--rerun-backtest`, when Max asks; a rerun on another pull is an extended-sample check, never new confirmation, and a verdict that differs from A100, or a hypothesis found supported, is labelled exploratory with a warning line, never a stop. Every build stops when the [backtest] pre-registration SHA-256 is not A100's: changed hypotheses need a new pre-registration with its own SHA-256 and A-number.

## Decided (18 Nov 2026): Phase 5 (A103)
- Curve state: the 20-day change in the rolled M1-M6 spread (% of M1, A84) against its rolling percentile: tightening at 0.90 or above, loosening at 0.10 or below, neutral otherwise (E1, E2). Descriptive. It shares the M1-M6 spread with the headline, so the two are not independent signals.
- Relative value: the middle and back pair dashboard flags and the butterfly dashboard flags, called "dislocations" (E5), each leg filtered at 1,000 lots of volume and 10,000 lots of open interest (config values, not sourced; half and double reported as sensitivity only) and flagged "possibly stale" on an unchanged settlement (E3, E4). Failing items are shown and labelled, never dropped.
- Directional: "no evidence" while no Phase 4 hypothesis is supported; never "neutral" (E7). The build stops if one is ever supported in A100's recorded verdicts; the reading uses those frozen verdicts on every build, and a rerun's supported verdict only warns (A139).
- A futures-only output (futures_assessments.csv and a report), no change to core or IndicatorOutput (E6).

## Open decisions
- Publication timing of PX_LAST and PX_VOLUME.
- How the range is extended forward each month (procedure and who does it).
