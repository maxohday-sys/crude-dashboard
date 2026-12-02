"""Phase 1 validation of the ICE Brent COT history.

FutOnly problems raise DataError. Combined problems are collected as warnings.
Run: PYTHONPATH=src python -m crude_dashboard.indicators.positioning.validation
"""
from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.positioning import loader
from crude_dashboard.indicators.positioning.loader import POSITION_FIELDS, LoadResult

LONGS = [f for f in POSITION_FIELDS if f.endswith("_long")]
SHORTS = [f for f in POSITION_FIELDS if f.endswith("_short")]
SPREADS = [f for f in POSITION_FIELDS if f.endswith("_spread")]


@dataclass
class ValidationReport:
    load: LoadResult
    futonly_year_counts: dict
    combined_year_counts: dict
    futonly_identity_dist: dict  # side -> {deviation: rows}
    combined_identity_dist: dict
    mm_net_change_corr: dict  # {"n": changes compared, "corr": Pearson or None}
    warnings: list


def check_continuity(dates: list, allowed_mondays: list) -> list:
    """Problems with a sorted as-of date list: weekday, duplicate or missing ISO weeks."""
    allowed = set(allowed_mondays)
    problems = []
    for d in dates:
        if d.weekday() == 1 or (d.weekday() == 0 and d in allowed):
            continue
        problems.append(f"{d}: as-of date is a {d:%A}, not a Tuesday or an allowed holiday Monday")
    for prev, cur in zip(dates, dates[1:]):
        w_prev = prev - timedelta(days=prev.weekday())  # ISO week's Monday
        w_cur = cur - timedelta(days=cur.weekday())
        if w_cur == w_prev:
            problems.append(f"duplicate ISO week: {prev} and {cur}")
        elif w_cur < w_prev:
            problems.append(f"dates not ascending: {prev} then {cur}")
        elif (w_cur - w_prev).days > 7:
            problems.append(f"missing ISO week(s) between {prev} and {cur}")
    return problems


def identity_deviations(df: pd.DataFrame) -> pd.DataFrame:
    """longs + all spreading - OI, and shorts + all spreading - OI, per row."""
    spread = df[SPREADS].sum(axis=1)
    return pd.DataFrame({
        "as_of_date": df["as_of_date"],
        "long": df[LONGS].sum(axis=1) + spread - df["open_interest"],
        "short": df[SHORTS].sum(axis=1) + spread - df["open_interest"],
    })


def _dist(dev: pd.DataFrame) -> dict:
    return {side: dict(sorted(Counter(int(x) for x in dev[side]).items())) for side in ("long", "short")}


def mm_net_change_corr(fut: pd.DataFrame, comb: pd.DataFrame) -> dict:
    """Informational: correlation of weekly managed-money net changes on common dates."""
    def net(df):
        return pd.Series((df["m_money_long"] - df["m_money_short"]).astype(float).values,
                         index=df["as_of_date"])
    levels = pd.concat([net(fut).rename("fut"), net(comb).rename("comb")], axis=1, join="inner")
    changes = levels.diff().dropna()
    corr = changes["fut"].corr(changes["comb"]) if len(changes) >= 3 else None
    return {"n": len(changes), "corr": None if corr is None or pd.isna(corr) else float(corr)}


def _year_counts(df):
    return dict(sorted(Counter(d.year for d in df["as_of_date"]).items()))


def validate(raw_dir: Path, cfg: dict | None = None) -> ValidationReport:
    cfg = cfg or loader.load_config()
    res = loader.load(raw_dir, cfg)
    fut, comb = res.futonly, res.combined
    warnings = list(res.warnings)
    allowed = cfg["continuity"]["allowed_mondays"]

    if fut.empty:
        raise DataError("no FutOnly rows found")
    problems = check_continuity(list(fut["as_of_date"]), allowed)
    if problems:
        raise DataError("FutOnly continuity: " + "; ".join(problems))
    fut_dev = identity_deviations(fut)
    bad = fut_dev[(fut_dev["long"] != 0) | (fut_dev["short"] != 0)]
    if len(bad):
        rows = ", ".join(f"{r.as_of_date} (long {r.long}, short {r.short})" for r in bad.head(10).itertuples())
        raise DataError(f"FutOnly identity fails on {len(bad)} rows: {rows}")

    warnings += [f"Combined continuity: {p}" for p in check_continuity(list(comb["as_of_date"]), allowed)]
    comb_dev = identity_deviations(comb)
    tol = cfg["identity"]["combined_tolerance"]
    for side in ("long", "short"):
        for r in comb_dev[comb_dev[side].abs() > tol].itertuples():
            warnings.append(f"Combined identity ({side}) off by {getattr(r, side)} on {r.as_of_date} (tolerance {tol})")
    only_fut = set(fut["as_of_date"]) - set(comb["as_of_date"])
    only_comb = set(comb["as_of_date"]) - set(fut["as_of_date"])
    if only_fut or only_comb:
        warnings.append(f"Combined vs FutOnly as-of dates differ: {len(only_fut)} only in FutOnly, "
                        f"{len(only_comb)} only in Combined")

    return ValidationReport(
        load=res,
        futonly_year_counts=_year_counts(fut),
        combined_year_counts=_year_counts(comb),
        futonly_identity_dist=_dist(fut_dev),
        combined_identity_dist=_dist(comb_dev),
        mm_net_change_corr=mm_net_change_corr(fut, comb),
        warnings=warnings,
    )


def format_report(rep: ValidationReport) -> str:
    res = rep.load
    lines = ["== Files =="]
    for f in res.files:
        extra = []
        if f.trailing_unnamed:
            extra.append("+1 unnamed trailing column (ignored)")
        if f.renamed:
            extra.append("renamed: " + ", ".join(f"{k}={v}" for k, v in f.renamed.items()))
        if f.name_diffs:
            extra.append(f"{len(f.name_diffs)} header names differ from reference")
        lines.append(f"{f.name}: {f.n_cols} cols, {f.n_rows} rows" + ("; " + "; ".join(extra) if extra else ""))
        for (market, kind), n in f.market_counts.items():
            lines.append(f"    {n:4d}  {kind:8s} {market}")
    lines.append("Matched columns not listed as renamed are identical to the reference file.")

    lines.append("\n== Rows per year (FutOnly / Combined) ==")
    for y in sorted(set(rep.futonly_year_counts) | set(rep.combined_year_counts)):
        lines.append(f"{y}: {rep.futonly_year_counts.get(y, 0)} / {rep.combined_year_counts.get(y, 0)}")
    for label, df in (("FutOnly", res.futonly), ("Combined", res.combined)):
        if len(df):
            lines.append(f"{label}: {len(df)} rows, {df['as_of_date'].iloc[0]} to {df['as_of_date'].iloc[-1]}")
            mondays = [str(d) for d in df["as_of_date"] if d.weekday() == 0]
            lines.append(f"    Monday as-of dates: {', '.join(mondays) or 'none'}")
    if len(res.combined):
        seg = res.combined.groupby("market")["as_of_date"].agg(["min", "max", "count"])
        for market, r in seg.iterrows():
            lines.append(f"    Combined segment {market}: {r['min']} to {r['max']} ({r['count']} rows)")

    lines.append("\n== Identity deviation (rows by deviation, contracts) ==")
    for label, dist in (("FutOnly", rep.futonly_identity_dist), ("Combined", rep.combined_identity_dist)):
        for side in ("long", "short"):
            lines.append(f"{label} {side}: {dist[side]}")

    c = rep.mm_net_change_corr
    corr = "n/a" if c["corr"] is None else f"{c['corr']:.4f}"
    lines.append(f"\n== Managed-money net weekly change, FutOnly vs Combined (informational) ==\n"
                 f"n = {c['n']}, Pearson = {corr}")

    lines.append(f"\n== Warnings ({len(rep.warnings)}) ==")
    lines += rep.warnings or ["none"]
    return "\n".join(lines)


def main() -> int:
    cfg = loader.load_config()
    try:
        rep = validate(paths.raw_dir(cfg["source_dir"]), cfg)
    except DataError as e:
        print(f"VALIDATION FAILED: {e}", file=sys.stderr)
        return 1
    print(format_report(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
