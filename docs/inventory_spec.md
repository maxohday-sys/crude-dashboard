# Oil inventories: spec (draft)

Independent indicator `inventory`, code in `src/crude_dashboard/indicators/inventory/`
(scope decision by Max, 20 Nov 2026; A126). Observed stocks only, shown region by region,
each labelled with its definition, frequency, data date, coverage and source. Free public
sources only, so it keeps working after Bloomberg access ends in June 2027. Max downloads
every raw file; Claude Code never fetches anything. Decisions and evidence: docs/assumptions.md
(A126 onward). Steps and status: PLAN.md, section "Inventory".

Nothing in this spec has been checked against a real file yet. Every statement about a
source's layout, units, release timing or revision practice is written from general
knowledge of the source, not from a file in data/raw/, and is marked **(to verify in I1)**.
Exception: the WPSR stage 1 files were read on 20 Nov 2026; what they showed, and Max's
answers D1-D5, are in A132 and in "WPSR as found (A132)" below.

## Decided by Max (20 Nov 2026, A126-A127)

1. No global observed total, no composite score, no direction claim, no analyst-consensus
   surprise. Regional observed stocks are shown side by side, each labelled with its
   definition, frequency, data date and coverage.
2. Component 5 may read the futures module's output files (Brent M1 and calendar spreads) in
   data/processed/ as read-only data. It never imports futures code. This is the only
   cross-module link (A127).
3. Commercial and strategic stocks are shown separately where the source allows it. Where it
   does not (JODI, combined OECD figures), the page says so.
4. The dashboard card headline is US commercial crude (excluding the strategic reserve)
   against the same week of prior years, labelled "US only".
5. One source per region; other sources are cross-checks only, so nothing is double counted.
6. China: an empty slot labelled "implied, not observed". Not built; Max agrees the method
   separately.
7. Singapore weekly product stocks and Japan's weekly petroleum statistics: reported on, not
   built on, until Max decides.
8. Build order: I1 source check and loaders on real files; I2 level and extremity; I3
   trajectory; I4 divergence; I5 historical context; I6 dashboard card and detail page.
   Changed by Max (23 Nov 2026, A151): I6.1 comes straight after I2, before I3-I5, so a
   visible card exists first (reason: time). The Details page shows the I3, I4 and I5
   sections as "not built" placeholders, laid out so each can be filled later without
   redoing the page. The headline name is "inventory.us_crude_seasonal_dev".

## Sources (all rows to verify in I1)

| Source | What | Frequency | Data date | Commercial / strategic | Revisions | Role |
|---|---|---|---|---|---|---|
| EIA Weekly Petroleum Status Report (WPSR), dnav series-history files | US crude excl. SPR, SPR, crude by PADD and Cushing, gasoline and distillate by PADD, products by type (gasoline, distillate, jet, residual, propane/propylene, other, total) | weekly | week ending Friday | separate | believed not revised after publication | US source |
| EIA Short-Term Energy Outlook (STEO), one file per monthly release | US inventories (the US table may split crude, SPR and products) and OECD commercial inventories, end of month | monthly release | month end | US: as the table splits it; OECD: commercial, crude and products combined | historical months are EIA estimates, revised from release to release; each release is kept as its own file | candidate OECD source or cross-check (Max decides at I1.5) |
| JODI Oil World Database | closing stocks by country, crude (yearly primary files) and total products (yearly secondary files), from 2002 (A143) | monthly | month end, about 2-3 months' lag | combined (includes government stocks; not separable) | the files hold only the latest revised values; latest month provisional; voluntary reporting; values may be decimal, and barrel figures for countries reporting in tonnes may be JODI's own conversions | candidate OECD Europe and OECD Asia Oceania source or cross-check (Max decides at I1.5) |
| Singapore weekly onshore product stocks; Japan (PAJ) weekly statistics | product stocks; crude and product stocks | weekly | - | - | - | not used until Max decides |
| China | no observed stock data | - | - | - | - | slot "implied, not observed", not built |

Region to source (decided by Max at I1.5, 22 Nov 2026, A146): US = EIA WPSR (decision 4).
OECD Europe = JODI; OECD Asia Oceania = JODI, labelled "excludes Israel". JODI's US figures
are not used, even as a cross-check. STEO has no role in the indicator for now. An "OECD total" is not shown beside the US and the
JODI regions, because it would count the US twice (decision 5). Region membership follows the
definition Max chooses (Q8), from a page Max saves.

### Publication timing and availability

- WPSR (to verify in I1): data for the week ending Friday, usually released the following
  Wednesday 10:30 Eastern; holiday weeks can be later, possibly by more than one day (for
  example Christmas or New Year on a Wednesday), and EIA's June 2022 systems outage delayed
  several releases (both unverified). The series-history files have no per-week release
  dates; the Contents sheet carries one file-level release date (as core/sources/eia_spot.py
  reads for the Brent file). Rule: available_from = the issue date of the WPSR that first
  carried that week, from the issue index (raw file 5),
  read by a tested reader. A week with no issue
  date in the list stops the build, except the weeks before the index begins (A132 D2: no
  available_from, used only as prior history from 2011-08-03, no output dated earlier). Guard:
  the latest week's available_from is on or before the file's own release date. Entry for any price comparison: the settlement of the first
  ICE trading day strictly after available_from (A128 item 6).
- STEO: available_from = the release date, read from the file if it states one, else from
  steo_release_dates.csv that Max types from the download page (raw file 8); a release with
  neither stops the build. A month's value is used only from releases in which the file itself
  shows it as historical, never forecast (Q2); a file that does not show the boundary stops
  the build and Max is asked. As found in I1.2 (A142): the files show it by italics (2010-01 to
  2020-01) or gray shading (2025-11, 2026-11), the marker each table's note names, checked
  against the Dates sheet's Last Historical Month where stated; Table 3a of 2025-11 and 2026-11
  names italics but shows only shading, which is used by Max's ruling and labelled
  steo_note_3a. No file states a release date: it comes from steo_release_dates.csv.
- JODI: no history of release dates exists and the yearly files hold only the latest revision.
  available_from of every file = the one shared download date of the set, recorded with each
  CSV's SHA-256 in inventory config.toml (a dated fact, as the Bloomberg pull's; A143). More
  than one download date stops (A143). How JODI history is
  used is Q3. As found in I1.3 (A144): closing stocks (CLOSTLV) in KBBL for CRUDEOIL and
  TOTPRODS, 2002-01 to 2026-09 (latest month provisional); "-" is no value, kept and labelled
  "meaning not defined in the saved JODI documents"; every OECD Europe and Asia Oceania
  member's barrels are JODI's conversions from metric tons (country notes) and are labelled
  so; Israel is in neither the CSVs nor the notes. KBBL "-" while KTONS or KL has a number
  stops the build in a member country until Max has seen the row (config kbbl_gap_seen).

### Point-in-time and first-published values

- WPSR: if I1.1 confirms weekly values are not revised (values extracted by a tested reader from
  archived WPSR issues, against the series-history file), series-history values are the first-published
  values. Any difference stops I1.1 and is reported, except the lease-stock definition
  (weeks to 2016-09-30), where today's restated history is used and labelled (A132 D1). The
  propane/propylene restatement (2015-01-02 to 2020-04-03, A132 finding 2) is labelled the same
  way, and the stop rule is lifted for those differences as for D1 (A132 D6, confirmed by
  Max, A133).
- STEO: the first-published value for month m = its value in the first release where m is
  historical, kept alongside its value in every later release, so revisions are visible.
  With only sample releases in I1, this is tested as a mechanism, not as a series.
- JODI: first-published values do not exist before Max's first archived download. From then
  on each monthly download is archived and revisions are found by comparing copies.

### ICE trading days for component 5 (inside A127)

ICE trading days are the dates of the rows of futures_rolled.csv with role "main", n_roll 5,
rank 1 (3,858 rows, 16 Nov 2011 to 28 Oct 2026 on the current build). Inventory does not
import the futures calendar. An entry or exit beyond the file's last date is blank. Spread:
futures_rolled_spreads.csv, role "main", n_roll 5, near_rank 1, far_rank 6 (M1-M6, the
spread of the futures headline, A80, A88); field chained_usd_bbl. M1: chained_log_pct.

## Components (raw data visible, no composite)

1. **Level.** Observed stocks by region and source, crude and products separate where the
   source allows, in the source's own unit as published (WPSR thousand barrels; JODI
   thousand barrels, possibly decimal; STEO million barrels). Inventory converts nothing; if
   JODI's barrel figures are its own tonne conversions for some countries, they are labelled
   so.
2. **Extremity.** For every series:
   - seasonal deviation: level minus the mean of the same week (weekly) or same calendar
     month (monthly) in each of the previous 5 years; blank unless all 5 are present (Q1);
   - percentile and z-score (core.prior_stats, prior values only) of the level, of the
     seasonal deviation and of the 1-period change, in both windows: expanding (weekly
     minimum 156, monthly 36) and rolling (weekly 260, monthly 60); the headline flag uses
     the rolling one, expanding alongside, as futures and positioning;
   - how unusual the latest build or draw is: percentile and z-score of the 1-period change
     against prior 1-period changes (both windows), and of the change minus the mean
     same-period change of the previous 5 years.
3. **Trajectory.** Builds and draws over 1, 2, 4, 8, 13, 26 and 52 weeks (weekly series)
   and 1, 2, 3, 6 and 12 months (monthly series), matched by date, never by row offset;
   blank when the base period is missing. Acceleration over h = change over the last h
   periods minus change over the h periods before them.
4. **Divergence.** Regions, and crude versus products, side by side over the same windows,
   each series at its own latest data date with its frequency and lag shown; the China slot
   as a row "implied, not observed (not built)". Nothing is summed or netted across regions.
5. **Historical context.** Past episodes with conditions similar to today's, defined in
   config before any return is computed (pre-registered, SHA-256 pinned, as futures P4.0),
   non-overlapping, using only values available at the time (available_from and
   first-published values). Brent M1 rolled log returns (%) and rolled M1-M6 changes
   ($/bbl) over 5, 21, 63 and 126 ICE trading days (1 week, 1, 3 and 6 months). Per
   horizon: number of episodes, non-overlapping n, median, mean, share positive and the
   distribution (min, quartiles, max). Fewer than 8 non-overlapping episodes: "insufficient
   evidence", no statistics. Labelled "evidence, not forecast" and "not tested for
   prediction". Similarity rule: Q5.

## Outputs (data/processed/, gitignored; written by the build, validated first)

| File | Contents |
|---|---|
| inventory_series.csv | one row per series: id, region, source, product, stock type (commercial, strategic, combined), definition, unit, frequency, reporting note (column reporting_note; Max, A150), first and last data date, latest available_from, stale days, value basis |
| inventory_levels.csv | long: series_id, data_date, available_from, value, unit, vintage, value_basis ("as published", "first published", "latest revised"), known_issue |
| inventory_steo_vintages.csv | STEO: release date x month x series, value, period_type ("historical" or "projected"; projected rows kept only to show the boundary, never used) |
| inventory_jodi_coverage.csv | JODI: country x month x product: reported or blank, assessment code; per-region coverage summary |
| inventory_extremity.csv | series_id, data_date, measure (level, seasonal_dev, change_1, change_1_seasonal), window, percentile, zscore, n_prior, seasonal baseline and years used |
| inventory_trajectory.csv | series_id, data_date, horizon, horizon_unit, change, acceleration, base date |
| inventory_divergence.csv | latest side-by-side table, one row per series and window, China slot row |
| inventory_context_episodes.csv, inventory_context_summary.csv | component 5 episodes and statistics |
| inventory_headline.csv | one IndicatorOutput row for US commercial crude, weekly, plus n_prior_rolling, n_prior_expanding and baseline_years columns (A129 P4); "not tested for prediction" in column evidence_status (Max, A150) |
| inventory_validation_report.txt | per-source checks, counts, definition breaks and warnings |

The headline is weekly, so core's IndicatorOutput ("daily" or "weekly") needs no change;
monthly series appear in the tables only (A128 item 1).

### Word scan (as A111, A118)

The direction-word scan (A111) covers every inventory output file's own text. Exempt as
these exact strings only, because they name a word to deny a claim or to describe a source's
column: "evidence, not forecast", "not tested for prediction", and the source's own labels
read verbatim from a raw file (for example STEO's own forecast marker), which are tested to
equal their source instead. The output column period_type uses "projected", not "forecast".
The exact exempt list is fixed in config before I2.4. As fixed (Max, 23 Nov 2026, A150): each
exemption is tied to one file and one column; the only one so far is "not tested for prediction"
in the headline's evidence_status column. Column names that held a listed word were renamed,
not exempted.

## Conventions

As docs/architecture.md: mid-rank percentiles on prior values only, z-score ddof 1, blanks
never filled, known issues and definition breaks labelled and kept, Int64 where a source's
values are whole thousand barrels (float otherwise), files written via .tmp and
byte-identical on rerun, truncate-and-recompute tests. Dashboard flag: "high" at or above
0.90, "low" at or below 0.10, inclusive, on the rolling percentile of the headline measure.
Stale thresholds per source: WPSR 9 days (Max, I1.5, A146: the longest normal gap between
issues), STEO 40 days (unsourced; not used while STEO has no role), JODI 45 days (unsourced), counted from the latest available_from. For JODI this measures how recently Max
downloaded the file, not whether JODI has published newer data, and the label says so.

## Raw files Max places for I1 (written 20 Nov 2026, from memory of the sites; not checked)

Claude Code has not opened these pages. If a page, link or file name differs from this list,
download what the page offers and tell Claude Code what you saw; nothing is guessed. Save
files exactly as downloaded (do not open and re-save them in Excel). Put an identical copy
in the archive folder named, as <name>_asof_DATE.<ext>, where DATE is the download date,
YYYY-MM-DD.

EIA weekly: data/raw/eia_wpsr/, identical copies in data/raw/eia_wpsr_archive/
1. eia.gov > Petroleum & Other Liquids > Data > Stocks > "Weekly Stocks of Crude Oil and
   Petroleum Products by Type", U.S. view: "Download Series History" (XLS). Save as
   pet_stoc_wstk_dcu_nus_w.xls.
2. Same Stocks area: crude oil stocks excluding SPR, by area (PAD districts and Cushing),
   weekly: "Download Series History". Save as wstk_crude_by_area_w.xls.
3. Same, by area, weekly: total motor gasoline, saved as wstk_gasoline_by_area_w.xls, and
   distillate fuel oil, saved as wstk_distillate_by_area_w.xls.
4. The EIA definitions and notes page for these weekly stock series (the "Definitions,
   Sources and Notes" link on the same pages), saved as PDF: wpsr_notes.pdf.

EIA weekly timing and revision check: data/raw/eia_wpsr_checks/ (item 5's archive copy in
data/raw/eia_wpsr_checks_archive/; item 6 has no archive copy, A131)
5. The WPSR archive of past issues (eia.gov > Petroleum Supply > Weekly Petroleum Status
   Report > past issues/archive), every page or year listing issue dates. Save each page as
   HTML only (A129 P2, confirmed A130) (browser: Save Page As, "Web Page, HTML Only"): wpsr_issue_index.html, or
   wpsr_issue_index_YYYY.html if split by year; PDF only if HTML cannot be saved. It should
   show the issue date of each report from 1982, or as far back as it goes; tell me where it
   stops.
6. Six past issues: the first issue in January of 2012, 2015, 2018, 2021 and 2024, and the
   latest. As placed (Max, A132): each issue's Table 4 CSV,
   wpsr_issue_YYYY-MM-DD_table4.csv (the issue's release date), because the issue web pages
   hold no stocks values; plus wpsr_issue_2016-10-05_table4.csv and
   wpsr_issue_2016-10-13_table4.csv to locate the lease-stock switch (no issue on 2016-10-12),
   and wpsr_issue_2020-04-08_table4.csv and wpsr_issue_2020-04-15_table4.csv to locate the
   propylene switch (A133). Placed 22 Nov 2026 and used in I1.1b (A141): the two switches are
   located between consecutive issues (lease stocks: 2016-10-05 / 2016-10-13, week 2016-09-30
   restated by 30,632; propylene at terminals: 2020-04-08 / 2020-04-15, week 2020-04-03 restated
   by 5,473). The text below is the
   original request (A130). Max will try each issue's web page in EIA's archive first (Max's example:
   .../archive/2026/2026_11_18/wpsr_2026_11_18.php), saved as HTML only:
   wpsr_issue_YYYY-MM-DD.html (the issue's release date). Only for an issue with no web
   page: its stocks table PDF (or the whole report) as wpsr_issue_YYYY-MM-DD.pdf (A130). If
   a saved page does not contain the stocks values itself, the reader stops and Max is
   asked.
7. Dropped (Max, 20 Nov 2026, A129): no values are typed from the PDFs. The as-published values
   (US crude excluding SPR, SPR, total motor gasoline, each issue's own latest week) and the
   issue dates are extracted from the saved files by a tested reader; Max spot-checks a
   few.

EIA STEO: data/raw/eia_steo/, identical copies in data/raw/eia_steo_archive/
(named steo_YYYY-MM_asof_DATE.<ext>, DATE the download date; Max, A141)
8. The current release's data tables, the "all tables" Excel file (eia.gov > Analysis &
   Projections > Short-Term Energy Outlook > data). Save as steo_YYYY-MM.<ext>, the release
   month, keeping the file's own extension (.xlsx or .xls).
9. From the STEO "Previous Issues" (archives) page, the same Excel file for four sample
   releases: January 2010, January 2015, January 2020, and the release 12 months before the
   current one. Same naming and original extension. If a release has no Excel file, note
   which. The full set of releases is downloaded only after I1.2 shows the files are usable
   and you choose STEO's role (I1.5).
10. steo_release_dates.csv in data/raw/eia_steo/, typed by you, columns
    release_month,release_date, for each file, from the page it came from, only if the page
    shows a release date.

JODI: data/raw/jodi/, identical copies in data/raw/jodi_archive/ (A143)
11. jodidata.org > Oil > Database > data downloads: the yearly World "Primary" (crude, NGL,
    other) and "Secondary" (products) CSVs, every year 2002 to 2026, all downloaded on one
    day (JODI offers no single file and no CSV zips). Save as jodi_primary_YYYY.csv and
    jodi_secondary_YYYY.csv; identical copies in data/raw/jodi_archive/ as
    jodi_primary_YYYY_asof_DATE.csv and jodi_secondary_YYYY_asof_DATE.csv. Tell me the
    download date. The .ivt whole-database file is not used.
12. The JODI documents (as saved, A143): the English manual jodi_oil_manual.pdf; the
    Definitions page jodi_oil_manual_definitions.pdf; the data downloads page
    jodi_data_downloads.pdf; the code list jodi_short_names.pdf (short names and full
    names); the country notes jodi_country_notes.xlsx. Archive copies as for every file
    (<name>_asof_DATE.<ext>), SHA-pinned in the real tests. The code definitions are copied
    into config.toml with the document and page cited; the I1.3 checks read the country
    notes workbook (country names and reporting-unit notes). No data value comes from a
    document.

Region definitions: data/raw/regions/
13. An iea.org page naming every member of OECD Europe and OECD Asia Oceania, with a date or
    edition (Q8, A129; for example an Oil Market Report's definitions or glossary section),
    saved as PDF: region_definitions.pdf, with an
    identical copy in data/raw/regions_archive/ as region_definitions_asof_DATE.pdf.

Stage 1 folders (confirmed by Max, 20 Nov 2026, A131):

| Item | File | Folder | Archive copy |
|---|---|---|---|
| 1 | pet_stoc_wstk_dcu_nus_w.xls | data/raw/eia_wpsr/ | data/raw/eia_wpsr_archive/pet_stoc_wstk_dcu_nus_w_asof_DATE.xls |
| 2 | wstk_crude_by_area_w.xls | data/raw/eia_wpsr/ | data/raw/eia_wpsr_archive/wstk_crude_by_area_w_asof_DATE.xls |
| 3 | wstk_gasoline_by_area_w.xls, wstk_distillate_by_area_w.xls | data/raw/eia_wpsr/ | data/raw/eia_wpsr_archive/, each as <name>_asof_DATE.xls |
| 4 | wpsr_notes.pdf | data/raw/eia_wpsr/ | data/raw/eia_wpsr_archive/wpsr_notes_asof_DATE.pdf |
| 5 | wpsr_issue_index.html (or wpsr_issue_index_YYYY.html if split by year) | data/raw/eia_wpsr_checks/ | data/raw/eia_wpsr_checks_archive/wpsr_issue_index_asof_DATE.html. Claude's proposal, accepted by Max (A132): .pdf if the index was saved as PDF; if split by year, each as wpsr_issue_index_YYYY_asof_DATE.html (the general <name>_asof_DATE rule) |
| 6 | wpsr_issue_YYYY-MM-DD_table4.csv (A132; was .html, .pdf fallback) | data/raw/eia_wpsr_checks/ | none (Claude's reason: each file is one dated issue, never replaced) |

DATE is the download date, YYYY-MM-DD.

Stages (Max, A129, A130): stage 1 = items 1-6; stage 2 = items 8-13; stage 3 = items
14-15, only if there is time. Item 5 as HTML; item 6 as Table 4 CSVs (A132). Item 10 (typed by Max, or
read from a saved page) is decided at stage 2 (A130 P3).

Optional, for the Singapore and Japan note (I1.4), no build:
14. data/raw/sg_stocks/: one sample of Singapore's weekly onshore oil stocks (Enterprise
    Singapore, or its table on SingStat or data.gov.sg) and that site's terms-of-use page as
    PDF.
15. data/raw/jp_paj/: one sample of the Petroleum Association of Japan's weekly statistics
    (English site, Statistics) and its terms page as PDF.

## Singapore and Japan (I1.4 note, 22 Nov 2026, A145)

Nothing was saved in data/raw/sg_stocks/ or data/raw/jp_paj/ (Max, 22 Nov 2026), so no sample
file or terms page was read and nothing is described from one. Both are left out of the
indicator as separate sources for now (decision 7: reported on, not built on, until Max decides).

- Japan: already covered monthly through the JODI loader (I1.3). Closing stocks in thousand
  barrels have a number in every month from 2002-01 to 2026-09 for crude (297 of 297) and
  total products (297 of 297), all assessment code 1; for example crude 332,902.9,
  332,615.47 and 344,075.82 and total products 108,848, 100,973 and 101,332 for January to
  March 2025 (Max's reading, confirmed in the loader's output). As for every OECD Asia
  Oceania member, these barrels are JODI's conversions from metric tons (country notes).
  Only the weekly detail of the Petroleum Association of Japan is left out.
- Singapore: JODI carries no Singapore stocks. Checked over every month of the 50 files
  (2002-01 to 2026-09): crude and total products closing stocks are "-" in all 297 months,
  assessment code 3, with no number in KTONS or KL either. The country notes (APEC sheet)
  say "Singapore submits imports and exports data only". A Singapore series would need a
  separate source. Max's search (22 Nov 2026): Enterprise Singapore's Statlink site
  (statlink.enterprisesg.gov.sg) has nothing downloadable for stocks; the weekly Enterprise
  Singapore figures he found cover light distillates, middle distillates and residues only
  (no crude) and reach the public through news reports and paid services whose terms he has
  not checked. So Singapore stays out. A Bloomberg terminal check for the series is on Max's
  list for his early December session (terminal access ends June 2027).

## WPSR as found (A132)

- Series by EIA id: US crude excl. SPR WCESTUS1 (restated, excluding lease stocks for all
  weeks; weeks to 2016-09-30 labelled, D1), SPR WCSSTUS1, crude incl. SPR WCRSTUS1, PADD 1-5
  WCESTP11-WCESTP51, Cushing W_EPC0_SAX_YCUOK_MBBL; gasoline WGTSTUS1 and WGTSTP11-51;
  distillate WDISTUS1 and WDISTP11-51; jet WKJSTUS1; residual WRESTUS1; propane/propylene
  WPRSTUS1 from 2015-01-02 (D5); other oils W_EPPO6_SAE_NUS_MBBL; total excl. SPR WTESTUS1,
  total incl. SPR WTTSTUS1;
  total products = WTESTUS1 - WCESTUS1, derived (D4). Final list fixed and reported in I1.1.
- Definition breaks: lease stocks (restated, labelled, D1); propylene at terminals in propane
  and the totals, 2015-01-02 to 2020-04-03 (restated, labelled, D6, A133); totals and total products at
  2015-01-02 (new series from that week, nothing reaches across it; A132 technical choice);
  2016-09-30 totals 30,632 below their parts (labelled).
- Timing: available_from from the issue index's own "Data ending" and release cells
  (2011-08-03 to now); weeks before it per D2.
- Revision check: as-published values from the Table 4 CSVs; file-name dates checked through
  the index (D3).

## Decided by Max: Q1-Q8 (20 Nov 2026, A129)

The recommended defaults of Q1-Q8 in PLAN.md are accepted, Q5 with a condition: the number
of matching weeks and non-overlapping episodes per horizon is reported before any return is
computed, and every statistic shows its sample size: a short clause on the card, full counts
on the detail page and in the report (A129 P4, A130). Still open, decided at I1.5 on the
evidence: the region-to-source choice and the JODI country sets (decided, A146; below).

## Decided by Max at I1.5 (22 Nov 2026, A146; evidence in docs/inventory_phase1_report.md)

1. Regions: US = WPSR; OECD Europe = JODI; OECD Asia Oceania = JODI, "excludes Israel"; JODI
   US not used.
2. JODI country sets (option A, Q4): history from 2002-01; OECD Europe = the 26 members other
   than Lithuania, the same set for crude and products; OECD Asia Oceania = Australia, Japan,
   Korea, New Zealand. A month where any set member has no number is blank for the region
   (so Europe's latest value is 2026-08 on the 22 Nov 2026 download). Lithuania is listed
   with its coverage, not added.
3. WPSR timing: available_from from the issue index, as built (A132 D2, A133), confirmed.
4. STEO: no role in the indicator for now; no download of every release. The five samples
   stay as I1.2 evidence.
5. Stale thresholds: WPSR 9 days (A115 rule: current while today is at most 9 days after the
   latest available_from); STEO 40 days, unused; JODI 45 days, unchanged until a second
   download shows the refresh interval.
