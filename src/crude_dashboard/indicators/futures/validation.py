"""Phase 1 validation and the two tables: contracts and daily (one row per contract per day).

Stops (DataError) on anything that would need a value to be invented: a blank price on
a trading day, a missing trading day inside a block, a block that ends or starts in
the wrong place, a closure list that contradicts the data. Reports, without stopping:
expiry-rule mismatches (Bloomberg is the source of truth), known issues, unchanged
settlements, blank volume and open interest, full-curve shortfalls and coverage.

Rows on listed exchange closures are dropped and listed, never filled: either PX_LAST
is "#N/A N/A", or the row repeats the previous price with a blank volume (Bloomberg
carried the value on a closed day).
"""
from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import calendar, contracts, loader

CONTRACT_COLUMNS = [
    "ticker", "bbg_ticker", "delivery_month", "expiry_bbg", "expiry_era", "expiry_rule",
    "expiry_rule_match", "window_start_expected", "first_data_date", "last_data_date",
    "last_usable_date", "n_rows_raw", "n_rows_dropped", "n_rows_kept", "block_status", "known_issue",
]
DAILY_COLUMNS = [
    "date", "ticker", "delivery_month", "expiry_bbg", "last_usable_date", "px_last", "px_volume",
    "open_int", "price_available_from", "oi_available_from", "px_unchanged", "volume_missing",
    "oi_missing", "known_issue",
]
DROP_NO_PRICE = "closed: no price"
DROP_CARRIED = "closed: price carried from previous day, no volume"


@dataclass(frozen=True)
class Dropped:
    ticker: str
    date: date
    reason: str
    px: float | None
    vol: int | None
    oi: int | None


@dataclass
class Result:
    raw: loader.RawPull
    contracts: pd.DataFrame
    daily: pd.DataFrame
    dropped: list
    warnings: list
    first_date_gap_max: tuple  # (calendar days, ticker)
    full_curve_shortfall: list  # (date, priced contracts among the first full_curve_months live)
    coverage: dict
    cof26_others_on_expiry: int | None  # contracts with a kept row on COF26's expiry day
    expiry_mismatches: list


def unchanged_flags(prices: list) -> list:
    """True where a price equals the previous one in the list (first is False)."""
    return [i > 0 and p == prices[i - 1] for i, p in enumerate(prices)]


def issue_label(issue: dict) -> str:
    return f"{issue['id']} ({issue['date'].isoformat()}): {issue['note']}; affects {issue['affects']}"


def _known_issues(cfg: dict) -> dict:
    out = {}
    for i in cfg.get("known_issues", []):
        if i["ticker"] in out:
            raise DataError(f"two known issues for {i['ticker']}")
        out[i["ticker"]] = i
    return out


def _closure_sets(cfg: dict) -> tuple:
    ic = cfg["ice_calendar"]
    listed = {*ic["closed_no_rows"], *ic["closed_no_price"], *ic["closed_carried"], *ic["confirmed_ice"],
              *ic["provisional"]}
    return listed, set(ic["closed_no_rows"])


def _split_closure_rows(raw: loader.RawPull, closures: set, no_rows: set) -> tuple:
    """(kept rows per ticker, dropped list). Stops on genuine-looking rows on a closure."""
    kept, dropped = {}, []
    for t, rows in raw.blocks.items():
        out, prev_px = [], None
        for r in rows:
            if r.date in closures:
                if r.date in no_rows:
                    raise DataError(f"{t} has a row on {r.date}, listed as a closure with no rows")
                if r.px is None:
                    reason = DROP_NO_PRICE
                elif r.vol is None and prev_px is not None and r.px == prev_px:
                    reason = DROP_CARRIED
                else:
                    raise DataError(f"{t} {r.date}: genuine-looking row (price {r.px}, volume {r.vol}) "
                                    f"on a listed closure")
                dropped.append(Dropped(t, r.date, reason, r.px, r.vol, r.oi))
                continue
            if r.px is None:
                raise DataError(f"data missing: {t} has no PX_LAST on {r.date}, an ICE trading day")
            out.append(r)
            prev_px = r.px
        kept[t] = out
    return kept, dropped


def _check_unlisted_closures(raw: loader.RawPull, closures: set):
    """A non-closure date on which every row carries the previous price with no volume."""
    by_date = {}
    for rows in raw.blocks.values():
        prev = None
        for r in rows:
            carried = prev is not None and r.px is not None and r.px == prev and r.vol is None
            by_date.setdefault(r.date, []).append(carried)
            if r.px is not None:
                prev = r.px
    bad = sorted(d for d, v in by_date.items() if d not in closures and all(v))
    if bad:
        raise DataError(f"suspected closure not in the ICE calendar (every row carries the previous "
                        f"price with no volume): {bad}")


def _check_calendar_vs_data(raw: loader.RawPull, ice: calendar.BusinessCalendar, closures: set):
    dates = {r.date for rows in raw.blocks.values() for r in rows}
    if not dates:
        raise DataError("no data rows in the pull")
    missing = [d for d in _weekdays(min(dates), max(dates)) if d not in dates and d not in closures]
    if missing:
        raise DataError(f"data missing: weekdays with no row in any block and not listed as closures: {missing}")


def _weekdays(a: date, b: date):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d
        d += timedelta(1)


def _contract_rows(raw, kept, dropped, ice, london, cfg, warnings) -> tuple:
    issues = _known_issues(cfg)
    used_issues = set()
    n_dropped = Counter(d.ticker for d in dropped)
    rows, gap_max, mismatches = [], (-1, None), []
    for c in raw.contracts:
        y, m = contracts.parse_ticker(c.ticker)
        era = contracts.expiry_era(y, m, cfg["old_rule_last_delivery"])
        rule = contracts.rule_expiry(y, m, london, cfg["old_rule_last_delivery"])
        if rule != c.expiry_bbg:
            mismatches.append((c.ticker, c.expiry_bbg, rule))
            warnings.append(f"expiry rule mismatch: {c.ticker} Bloomberg {c.expiry_bbg}, {era} rule {rule}")
        ws = contracts.window_start(c.expiry_bbg, cfg["history_months"])
        block, keep = raw.blocks[c.ticker], kept[c.ticker]
        expected_end = min(c.expiry_bbg, raw.as_of)
        # window not started: no ICE trading day from the window start to the pull end
        starts_after_pull = ws > raw.as_of or ((raw.as_of - ws).days < 7 and not ice.open_days(ws, raw.as_of))
        issue = issues.get(c.ticker)
        if not block:
            if not starts_after_pull:
                raise DataError(f"{c.ticker}: empty block, but its window started {ws} (pull end {raw.as_of})")
            status, first, last, last_usable = "empty by design", None, None, c.expiry_bbg
        else:
            if starts_after_pull:
                raise DataError(f"{c.ticker}: block filled, but its window starts {ws}, after the pull end")
            first, last = block[0].date, block[-1].date
            gap = (first - ws).days
            if gap < 0 or gap > cfg["first_date_tolerance_days"]:
                raise DataError(f"{c.ticker}: first date {first} is {gap} days from the window start {ws} "
                                f"(tolerance 0 to {cfg['first_date_tolerance_days']})")
            if gap > gap_max[0]:
                gap_max = (gap, c.ticker)
            if issue is not None:
                if last != issue["last_data_date"]:
                    raise DataError(f"known issue {issue['id']}: expected last data date "
                                    f"{issue['last_data_date']}, data ends {last}; review it")
                used_issues.add(c.ticker)
                last_usable = issue.get("last_usable_date")
                if last_usable not in (issue["last_data_date"], c.expiry_bbg):
                    raise DataError(f"known issue {issue['id']}: last_usable_date must be the last data date "
                                    f"{issue['last_data_date']} or the expiry {c.expiry_bbg}, got {last_usable}")
                warnings.append("known issue: " + issue_label(issue))
            elif last != expected_end:
                raise DataError(f"{c.ticker}: last date {last}, expected {expected_end} "
                                f"(earlier of expiry {c.expiry_bbg} and pull end {raw.as_of})")
            else:
                last_usable = c.expiry_bbg
            missing = [d for d in ice.open_days(first, last) if d not in {r.date for r in block}]
            if missing:
                raise DataError(f"data missing: {c.ticker} has no row on ICE trading days {missing[:10]}"
                                f"{' ...' if len(missing) > 10 else ''}")
            status = "filled"
        rows.append({
            "ticker": c.ticker, "bbg_ticker": f"{c.ticker} Comdty", "delivery_month": c.delivery_month,
            "expiry_bbg": c.expiry_bbg, "expiry_era": era, "expiry_rule": rule,
            "expiry_rule_match": rule == c.expiry_bbg, "window_start_expected": ws,
            "first_data_date": first, "last_data_date": last, "last_usable_date": last_usable,
            "n_rows_raw": len(block), "n_rows_dropped": n_dropped.get(c.ticker, 0), "n_rows_kept": len(keep),
            "block_status": status, "known_issue": issue_label(issue) if issue else None,
        })
    unused = set(issues) - used_issues
    if unused:
        raise DataError(f"known issues for tickers with no data: {sorted(unused)}")
    table = pd.DataFrame(rows, columns=CONTRACT_COLUMNS)
    for col in ("n_rows_raw", "n_rows_dropped", "n_rows_kept"):
        table[col] = table[col].astype("Int64")
    table["expiry_rule_match"] = table["expiry_rule_match"].astype(bool)
    return table, gap_max, mismatches


def _daily(raw, kept, ct: pd.DataFrame, ice, cfg) -> pd.DataFrame:
    meta = ct.set_index("ticker")
    issues = _known_issues(cfg)
    cols = {k: [] for k in DAILY_COLUMNS}
    for c in raw.contracts:
        rows = kept[c.ticker]
        flags = unchanged_flags([r.px for r in rows])
        lu = meta.loc[c.ticker, "last_usable_date"]
        for r, unchanged in zip(rows, flags):
            pa, oa = calendar.availability(r.date, ice)
            issue = issues.get(c.ticker)
            label = issue_label(issue) if issue and r.date == issue["last_data_date"] else None
            for k, v in (("date", r.date), ("ticker", c.ticker), ("delivery_month", c.delivery_month),
                         ("expiry_bbg", c.expiry_bbg), ("last_usable_date", lu), ("px_last", r.px),
                         ("px_volume", r.vol), ("open_int", r.oi), ("price_available_from", pa),
                         ("oi_available_from", oa), ("px_unchanged", unchanged),
                         ("volume_missing", r.vol is None), ("oi_missing", r.oi is None),
                         ("known_issue", label)):
                cols[k].append(v)
    df = pd.DataFrame(cols, columns=DAILY_COLUMNS)
    df["px_last"] = df["px_last"].astype("float64")
    df["px_volume"] = pd.array(df["px_volume"].tolist(), dtype="Int64")
    df["open_int"] = pd.array(df["open_int"].tolist(), dtype="Int64")
    for col in ("px_unchanged", "volume_missing", "oi_missing"):
        df[col] = df[col].astype(bool)
    order = {c.ticker: i for i, c in enumerate(raw.contracts)}
    df = df.assign(_o=df["ticker"].map(order)).sort_values(["date", "_o"], kind="stable")
    df = df.drop(columns="_o").reset_index(drop=True)
    if df.duplicated(["ticker", "date"]).any():
        raise DataError("duplicate (ticker, date) rows in the daily table")
    if not ((df["price_available_from"] > df["date"]).all()
            and (df["oi_available_from"] > df["price_available_from"]).all()):
        raise DataError("availability dates not after the data date")
    return df


def _full_curve(ct: pd.DataFrame, daily: pd.DataFrame, ice, as_of: date, cfg: dict) -> list:
    """Days whose first k ranked contracts are not all priced. Rank rule A69: a contract
    has a rank only on days strictly before its last trading day (Bloomberg expiry)."""
    k, start = cfg["full_curve_months"], cfg["full_curve_start"]
    priced = set(zip(daily["ticker"], daily["date"]))
    exp = sorted(zip(ct["expiry_bbg"], ct["ticker"]))
    out = []
    if start > as_of:
        return out
    for d in ice.open_days(start, as_of):
        live = [t for e, t in exp if e > d][:k]
        n = sum((t, d) in priced for t in live)
        if n < k:
            out.append((d, n))
    return out


def _coverage(ct: pd.DataFrame, as_of: date, ice, cfg: dict) -> dict:
    """Last ICE trading day on which the table gives k ranked contracts (A69: the k-th
    last expiry must be strictly after the day; A61 as amended)."""
    k = cfg["full_curve_months"]
    exp = sorted(ct["expiry_bbg"])
    last_full = ice.previous_open(exp[-k]) if len(exp) >= k else None
    days = (last_full - as_of).days if last_full else None
    return {"last_full_date": last_full, "days_after_pull_end": days,
            "next_ticker": contracts.next_ticker(cfg["last_ticker"]),
            "warn": days is None or days <= cfg["coverage_warning_days"]}


def validate(path: Path, cfg: dict | None = None) -> Result:
    cfg = cfg or loader.load_config()
    raw = loader.load_pull(path, cfg)
    ice, london = calendar.from_config(cfg)
    closures, no_rows = _closure_sets(cfg)
    warnings = []
    kept, dropped = _split_closure_rows(raw, closures, no_rows)
    ct, gap_max, mismatches = _contract_rows(raw, kept, dropped, ice, london, cfg, warnings)
    _check_calendar_vs_data(raw, ice, closures)
    _check_unlisted_closures(raw, closures)
    daily = _daily(raw, kept, ct, ice, cfg)
    shortfall = _full_curve(ct, daily, ice, raw.as_of, cfg)
    if shortfall:
        warnings.append(f"full curve: {len(shortfall)} trading days with fewer than "
                        f"{cfg['full_curve_months']} priced contracts, first {shortfall[0]}")
    cov = _coverage(ct, raw.as_of, ice, cfg)
    if cov["warn"]:
        warnings.append(f"coverage: full M1-M{cfg['full_curve_months']} ends {cov['last_full_date']}, "
                        f"within {cfg['coverage_warning_days']} days; add {cov['next_ticker']}")
    cof26 = None
    issue = _known_issues(cfg).get("COF26")
    if issue is not None:
        cof26 = int((daily["date"] == issue["date"]).sum())
    return Result(raw, ct, daily, dropped, warnings, gap_max, shortfall, cov, cof26, mismatches)


def _months_to_expiry(d: date, e: date) -> int:
    return (e.year - d.year) * 12 + e.month - d.month


def format_report(res: Result, cfg: dict) -> str:
    raw, ct, d = res.raw, res.contracts, res.daily
    L = ["== File ==",
         f"{raw.path.name}  pull end {raw.as_of}  SHA-256 {raw.sha256}",
         "Archive copy identical; no formulas; sheets contract_tickers and Pull.",
         "", "== Contracts ==",
         f"{len(ct)} tickers {ct['ticker'].iloc[0]} to {ct['ticker'].iloc[-1]}; "
         f"{(ct['block_status'] == 'filled').sum()} filled blocks, "
         f"{(ct['block_status'] == 'empty by design').sum()} empty by design: "
         + ", ".join(ct.loc[ct['block_status'] == 'empty by design', 'ticker']),
         f"Largest gap between window start and first row: {res.first_date_gap_max[0]} calendar days "
         f"({res.first_date_gap_max[1]}); tolerance {cfg['first_date_tolerance_days']}.",
         "", "== Rows ==",
         f"Raw data rows: {raw.n_rows:,}",
         f"Dropped rows (listed closures): {len(res.dropped)}",
         f"Kept rows (daily table): {len(d):,}",
         f"'#N/A N/A' cells in the file: " + ", ".join(f"{k} {v}" for k, v in raw.na_counts.items()),
         "", "== Dropped rows ==", "date        reason                                               rows  tickers"]
    groups = {}
    for x in res.dropped:
        groups.setdefault((x.date, x.reason), []).append(x.ticker)
    for (dt_, reason), ts in sorted(groups.items()):
        L.append(f"{dt_}  {reason:52s} {len(ts):4d}  {', '.join(ts)}")
    ic = cfg["ice_calendar"]
    L += ["", "== ICE trading calendar ==",
          f"Coverage {ic['coverage_start']} to {ic['coverage_end']}.",
          f"Closures inferred from data (not confirmed by ICE): "
          f"{len(ic['closed_no_rows']) + len(ic['closed_no_price']) + len(ic['closed_carried'])}: "
          f"{len(ic['closed_no_rows'])} weekdays with no rows, "
          f"{len(ic['closed_no_price'])} with no price ({', '.join(map(str, ic['closed_no_price']))}), "
          f"{len(ic['closed_carried'])} with carried prices ({', '.join(map(str, ic['closed_carried']))}).",
          f"Closures confirmed by ICE (IFEU Trading Schedule, July 2026): {len(ic['confirmed_ice'])}: "
          + ", ".join(map(str, ic["confirmed_ice"])),
          "PROVISIONAL closures: " + (", ".join(map(str, ic["provisional"])) or "none"),
          "Sunday Christmas or New Year's Day -> following Monday closed; Saturday -> not: "
          "an observation, not a rule.",
          f"Last data date {d['date'].max()}: price usable {d['price_available_from'].max()}, "
          f"open interest usable {d['oi_available_from'].max()}."]
    L += ["", "== Expiry cross-check (era-aware rule vs Bloomberg LAST_TRADEABLE_DT) ==",
          f"Old 15-day rule (to {cfg['old_rule_last_delivery']} delivery): "
          f"{(ct['expiry_era'] == contracts.OLD_ERA).sum()} contracts; new rule: "
          f"{(ct['expiry_era'] == contracts.NEW_ERA).sum()} contracts.",
          f"Mismatches: {len(res.expiry_mismatches)}"]
    L += [f"    {t}: Bloomberg {b}, rule {r}" for t, b, r in res.expiry_mismatches]
    vol = d[d["volume_missing"]]
    buckets = Counter()
    for dt_, e in zip(vol["date"], vol["expiry_bbg"]):
        m = _months_to_expiry(dt_, e)
        buckets["0-2" if m < 3 else "3-5" if m < 6 else "6-11" if m < 12 else "12+"] += 1
    by_t = vol["ticker"].value_counts()
    L += ["", "== Blank volume (kept rows; left blank, flagged) ==",
          f"{len(vol)} rows on {vol['date'].nunique()} dates in {len(by_t)} contracts.",
          "By months to expiry: " + ", ".join(f"{k}: {buckets.get(k, 0)}" for k in ("0-2", "3-5", "6-11", "12+")),
          "Most: " + ", ".join(f"{t} {n}" for t, n in by_t.head(8).items())]
    oi = d[d["oi_missing"]]
    L += ["", "== Blank open interest (kept rows; left blank, flagged) ==", f"{len(oi)} rows:"]
    exp_day = oi["date"] == oi["expiry_bbg"]
    L += [f"    {r.ticker} {r.date}" + ("  (expiry day)" if e else "") for r, e in zip(oi.itertuples(), exp_day)]
    un = d[d["px_unchanged"]]
    runs = Counter()
    for t, g in d.groupby("ticker", sort=False):
        run = 0
        for f in g["px_unchanged"]:
            run = run + 1 if f else 0
            if run:
                runs[t] = max(runs[t], run)
    by_un = un["ticker"].value_counts()
    L += ["", "== Unchanged settlements (same price as the previous kept row; flagged, kept) ==",
          f"{len(un)} rows; longest run {max(runs.values()) if runs else 0}; "
          f"most: " + ", ".join(f"{t} {n}" for t, n in by_un.head(3).items())]
    cov = res.coverage
    L += ["", "== Coverage ==",
          f"The ticker table gives a full M1-M{cfg['full_curve_months']} up to {cov['last_full_date']} "
          f"({cov['days_after_pull_end']} days after the pull end); warning threshold "
          f"{cfg['coverage_warning_days']} days: {'WARNING' if cov['warn'] else 'not reached'}. "
          f"Next ticker to add: {cov['next_ticker']}.",
          f"Full curve from {cfg['full_curve_start']}: "
          + ("every ICE trading day has all " + str(cfg['full_curve_months']) + " nearest contracts priced."
             if not res.full_curve_shortfall else
             f"{len(res.full_curve_shortfall)} days short: {res.full_curve_shortfall[:10]}")]
    L += ["", "== Known issues =="]
    lab = ct.loc[ct["known_issue"].notna(), ["ticker", "known_issue"]]
    L += [f"{t}: {k}" for t, k in lab.itertuples(index=False)] or ["none"]
    if res.cof26_others_on_expiry is not None:
        L.append(f"Other contracts with a price on 2025-11-28: {res.cof26_others_on_expiry} "
                 "(the exchange was open; COF26's final settlement is missing from Bloomberg's history).")
    first, last = d["date"].min(), d["date"].max()
    L += ["", "== Candidate sub-period break points (for decision; not used) ==",
          f"Data span {first} to {last}; full curve from {cfg['full_curve_start']}.",
          "Expiry rule change: COG16 (last old-rule contract) expired 2016-01-14; COH16 (first new-rule) "
          "expired 2016-01-29.",
          "2020 (named for review)."]
    L += ["", f"== Warnings ({len(res.warnings)}) =="] + (res.warnings or ["none"])
    return "\n".join(L)


def main() -> int:
    cfg = loader.load_config()
    from crude_dashboard.core import paths
    try:
        res = validate(loader.find_current_pull(paths.raw_dir(cfg["source_dir"]), cfg), cfg)
    except DataError as e:
        print(f"VALIDATION FAILED: {e}", file=sys.stderr)
        return 1
    print(format_report(res, cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
