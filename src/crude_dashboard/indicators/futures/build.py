"""Futures build: Phase 1 tables, Phase 2 curve series, Phase 3 signals, the Phase 4 backtest, the
Phase 5 assessments (A103-A107) and the reports.

Run: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
Rerun the Phase 4 backtest (only when Max asks, A138, A139):
PYTHONPATH=src python -m crude_dashboard.indicators.futures.build --rerun-backtest
An ordinary build does no Phase 4 work and leaves the four Phase 4 files as they are; the
assessments always use A100's verdicts, frozen in config.toml [prereg_run]. Every build stops
when the [backtest] pre-registration SHA-256 is not A100's (A139).
Validation, the rank series (P2.1, A69), the constant-maturity series with its no-jump
check (P2.2, A68), the trade returns (P2.3, A67, A71) and the Phase 3 signals (curve
shape P3.1, extremity P3.2, spread momentum P3.3, curvature P3.4, price momentum P3.5, headline P3.6,
relative value P3.7; A75-A80, A84, A88, A91) and, with --rerun-backtest only, the Phase 4 series (P4.1, A96, A97) are computed first; nothing is written if any fails. Outputs go to
data/processed/.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import (assessments, backtest, constant_maturity, curve, forward, headline, loader, returns, runs,
                                                signals, validation)

DEFAULT_OUT_DIR = paths.PROCESSED_DIR
CONTRACTS_NAME = "futures_contracts.csv"
DAILY_NAME = "futures_daily.csv"
REPORT_NAME = "futures_validation_report.txt"
RANKS_NAME = "futures_ranks.csv"
CM_NAME = "futures_cm.csv"
ROLLED_NAME = "futures_rolled.csv"
SPREADS_NAME = "futures_rolled_spreads.csv"
FIXED_NAME = "futures_fixed_returns.csv"
SHAPE_NAME = "futures_curve_shape.csv"
EXTREMITY_NAME = "futures_extremity.csv"
MOMENTUM_NAME = "futures_spread_momentum.csv"
CURVATURE_NAME = "futures_curvature.csv"
PRICE_MOMENTUM_NAME = "futures_price_momentum.csv"
HEADLINE_NAME = "futures_headline.csv"
RV_NAME = "futures_relative_value.csv"
BT_SERIES_NAME = "futures_bt_series.csv"
FORWARD_NAME = "futures_forward.csv"
BACKTEST_NAME = "futures_backtest.csv"
BT_REPORT_NAME = "futures_backtest_report.txt"
PHASE4_NAMES = (BT_SERIES_NAME, FORWARD_NAME, BACKTEST_NAME, BT_REPORT_NAME)
ASSESS_NAME = "futures_assessments.csv"
DIS_NAME = "futures_dislocations.csv"
ASSESS_REPORT_NAME = "futures_assessments_report.txt"
PHASE5_NAMES = (ASSESS_NAME, DIS_NAME, ASSESS_REPORT_NAME)


def _write_csv(df: pd.DataFrame, path: Path):
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False, na_rep="", lineterminator="\n")
    tmp.replace(path)


def _write_text(text: str, path: Path):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text + "\n")
    tmp.replace(path)


def _warn(line: str) -> None:
    print(line, file=sys.stderr)


def format_not_rerun(cfg: dict) -> str:
    """The validation report's Phase 4 section on an ordinary build (A139)."""
    pr = cfg["prereg_run"]
    v = "; ".join(f"{h} {x}" for h, x in pr["verdicts"].items())
    return "\n".join([
        "== Phase 4 backtest ==",
        f"Not rerun on this build (A138, A139): the assessments use A100's verdicts, frozen in config.toml "
        f"[prereg_run] (pull ending {pr['pull_end']:%d %b %Y}, {pr['pull']}): {v}.",
        f"The Phase 4 files in the output folder ({', '.join(PHASE4_NAMES)}) are left as the last build run with "
        "--rerun-backtest wrote them, if any; the backtest report names its pull.",
        "To rerun the backtest: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build --rerun-backtest"])


def run(pull: Path | None = None, out_dir: Path = DEFAULT_OUT_DIR, cfg: dict | None = None, *,
        rerun_backtest: bool = False, warn=_warn) -> validation.Result:
    """The futures build. rerun_backtest (--rerun-backtest) reruns Phase 4; otherwise no Phase 4 work is done and
    the four Phase 4 files are left untouched (A139 Q1). warn receives the Q3 warning lines of a rerun."""
    cfg = cfg or loader.load_config()
    if cfg.get("backtest") is not None:  # Q4 (A139): every build, before anything is read or written
        runs.check_spec(cfg, backtest.prereg_sha256(cfg))
    pull = Path(pull) if pull is not None else loader.find_current_pull(paths.raw_dir(cfg["source_dir"]), cfg)
    res = validation.validate(pull, cfg)  # raises DataError before anything is written
    ranks = curve.from_validation(res, cfg)
    checked = curve.last_trading_day_check(res.contracts, ranks)
    cm = constant_maturity.cm_series(ranks, cfg["cm_tenors"])
    tol = cfg["cm_identity_tolerance"]
    jumps = constant_maturity.jump_check(cm, tol)
    rets = returns.from_validation(res, ranks, cfg)
    sc = cfg["signals"]
    shape = signals.curve_shape(ranks, sc["shape_pairs"])
    ext = signals.extremity(shape, sc["min_prior"], sc["rolling_window"], sc["tie_decimals"])
    mom = signals.spread_momentum(rets.spreads, ranks, sc["momentum_horizons"], cfg["returns"]["roll_days_before_expiry"],
                                  sc["min_prior"], sc["rolling_window"], sc["tie_decimals"])
    cv = signals.curvature(ranks, sc["butterflies"], sc["min_prior"], sc["rolling_window"], sc["tie_decimals"],
                           sc["unusual_low"], sc["unusual_high"], sc["dashboard_flag_window"])
    pmom = signals.price_momentum(rets.rolled, sc["price_momentum_ranks"], tuple(sc["front_back"]),
                                  sc["momentum_horizons"], cfg["returns"]["roll_days_before_expiry"],
                                  sc["min_prior"], sc["rolling_window"], sc["tie_decimals"])
    rvt = signals.relative_value(ranks, res.daily, sc["rv_pairs"], sc["min_prior"], sc["rv_flag_z"],
                                 sc["rv_dashboard_exclude"])
    rv_text = signals.format_rv_section(rvt, signals.rv_summary(rvt, ranks, cv, sc["rv_butterflies"],
                                                                 signals.DTE_BUCKETS), sc["rv_flag_z"],
                                        sc["rv_dashboard_exclude"])
    hc = cfg["headline"]
    if hc["enabled"]:  # a missing pair or change horizon stops the build (headline.headline)
        out, det = headline.headline(shape, ext, mom, rets.spreads, cfg["returns"]["roll_days_before_expiry"],
                                     tuple(hc["pair"]), hc["change_days"], hc["percentile_window"],
                                     hc["flag_low"], hc["flag_high"],
                                     f"Bloomberg pull {res.raw.path.name} (SHA-256 {res.raw.sha256})")
        hl_row, hl_text = headline.as_row(out, det), headline.format_section(headline.as_row(out, det))
    else:
        hl_row, hl_text = None, headline.format_section(None, "headline disabled in config ([headline] enabled)")
    days = sorted(ranks["date"].unique())
    bt = cfg.get("backtest")
    run_lab, warnings = None, []
    if bt is not None and rerun_backtest:  # Phase 4 (A95-A97), only with --rerun-backtest (A139)
        bts = forward.phase4_series(rets.rolled, res.daily, cfg["returns"]["roll_days_before_expiry"],
                                    bt["extra_spread_pairs"], sc["butterflies"])
        n5 = cfg["returns"]["roll_days_before_expiry"]
        tg = forward.target_series(rets.rolled, res.daily, n5,
                                   [tuple(p) for p in cfg["returns"]["spread_pairs"] + bt["extra_spread_pairs"]],
                                   sc["butterflies"])
        fwd = forward.forward_table(tg, ranks, sorted({bt["primary_horizon"], *bt["context_horizons"]}))
        tables = {"shape": shape, "ext": ext, "mom": mom, "cv": cv, "pmom": pmom, "rv": rvt}
        btr, prim = backtest.run(cfg, tables, fwd, days)
        # which run this is (PLAN L3, A138): the pre-registered run on A100's pull, else an extended-sample check,
        # and an exploratory run whenever the pre-registration SHA-256 differs from A100's
        run_lab = runs.run_label(cfg, res.raw.path.name, res.raw.sha256, res.raw.as_of,
                                 {h: r["verdict"] for h, r in prim.items()}, spec_sha256=backtest.prereg_sha256(cfg))
        bt_text = "\n\n".join([format_phase4_series(bts), format_forward(fwd),
                                backtest.format_section(btr, prim, cfg, backtest.prereg_sha256(cfg), run=run_lab)])
        bt_report = backtest.format_report(btr, prim, cfg, backtest.prereg_sha256(cfg),
                                           f"Bloomberg pull {res.raw.path.name} (SHA-256 {res.raw.sha256})", run=run_lab)
        warnings = runs.rerun_warnings(run_lab)  # Q3 (A139): warned, never stopped
    elif bt is not None:  # ordinary build: no Phase 4 work; A100's verdicts as recorded (A139)
        bts = fwd = btr = bt_report = None
        run_lab = runs.frozen_label(cfg)
        bt_text = format_not_rerun(cfg)
    else:
        bts = fwd = btr = bt_report = None
        bt_text = "== Phase 4 backtest ==\nPhase 4 backtest not configured ([backtest] absent)"
    ac = cfg.get("assessments")
    if ac is not None:  # Phase 5 (A103-A107)
        if bt is None:
            raise DataError("assessments need the Phase 4 verdicts ([backtest] is absent)")
        cs = assessments.curve_state(mom, tuple(ac["curve_pair"]), ac["curve_horizon"], ac["curve_window"],
                                     ac["curve_low"], ac["curve_high"])
        dis = assessments.dislocations(rvt, cv, res.daily, days, ac["min_leg_volume"], ac["min_leg_oi"],
                                       sc["dashboard_flag_window"])
        verdicts = dict(cfg["prereg_run"]["verdicts"])  # A100's, frozen, on every build (A139)
        dirn = assessments.directional(verdicts, [h["id"] for h in bt["hypotheses"]], cs["date"],
                                       cs["price_available_from"], run=run_lab)
        nts = assessments.notes(bt, verdicts, ac, run=run_lab)
        summ = assessments.summary(cs, dis, dirn, rvt, cv, sc["rv_dashboard_exclude"], sc["dashboard_flag_window"],
                                   nts)
        lo, hi = ac["liquidity_sensitivity"]
        counts = assessments.fail_counts(dis, ac["min_leg_volume"], ac["min_leg_oi"], [lo, 1.0, hi])
        rv_latest = summ.loc[summ["assessment"] == "relative value", "reading"].iloc[-1]
        as_report = assessments.format_report(cs, dis, dirn, counts, ac,
                                              None if hl_row is None else hl_row.iloc[0].to_dict(), nts, rv_latest)
    else:
        summ = dis = as_report = None
    report = "\n\n".join([validation.format_report(res, cfg), curve.format_section(ranks, checked, cfg),
                           constant_maturity.format_section(cm, jumps, tol), returns.format_section(rets, cfg),
                           signals.format_shape_section(shape),
                           signals.format_extremity_section(ext, sc["min_prior"], sc["rolling_window"]),
                           signals.format_momentum_section(mom),
                           signals.format_curvature_section(cv, sc["unusual_low"], sc["unusual_high"],
                                                            sc["dashboard_flag_window"]),
                           signals.format_price_momentum_section(pmom), rv_text, hl_text, bt_text])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(res.contracts, out_dir / CONTRACTS_NAME)
    _write_csv(res.daily, out_dir / DAILY_NAME)
    _write_csv(ranks, out_dir / RANKS_NAME)
    _write_csv(cm, out_dir / CM_NAME)
    _write_csv(rets.rolled, out_dir / ROLLED_NAME)
    _write_csv(rets.spreads, out_dir / SPREADS_NAME)
    _write_csv(rets.fixed, out_dir / FIXED_NAME)
    _write_csv(shape, out_dir / SHAPE_NAME)
    _write_csv(ext, out_dir / EXTREMITY_NAME)
    _write_csv(mom, out_dir / MOMENTUM_NAME)
    _write_csv(cv, out_dir / CURVATURE_NAME)
    _write_csv(pmom, out_dir / PRICE_MOMENTUM_NAME)
    _write_csv(rvt, out_dir / RV_NAME)
    if hl_row is not None:
        _write_csv(hl_row, out_dir / HEADLINE_NAME)
    else:  # never leave an earlier run's headline in place (a derived output, not raw data)
        (out_dir / HEADLINE_NAME).unlink(missing_ok=True)
    if bts is not None:
        _write_csv(bts, out_dir / BT_SERIES_NAME)
        _write_csv(fwd, out_dir / FORWARD_NAME)
        _write_csv(btr, out_dir / BACKTEST_NAME)
        _write_text(bt_report, out_dir / BT_REPORT_NAME)
    elif bt is None:  # never leave an earlier run's Phase 4 files in place (derived outputs, not raw data)
        for name in PHASE4_NAMES:
            (out_dir / name).unlink(missing_ok=True)
    # else: an ordinary build leaves the Phase 4 files untouched, neither rewritten nor removed (A139 Q1)
    if summ is not None:
        _write_csv(summ, out_dir / ASSESS_NAME)
        _write_csv(dis, out_dir / DIS_NAME)
        _write_text(as_report, out_dir / ASSESS_REPORT_NAME)
    else:  # never leave an earlier run's Phase 5 files in place (derived outputs, not raw data)
        for name in PHASE5_NAMES:
            (out_dir / name).unlink(missing_ok=True)
    _write_text(report, out_dir / REPORT_NAME)
    for line in warnings:
        warn(line)
    return res


def format_phase4_series(s: pd.DataFrame) -> str:
    L = ["== Phase 4 rolled spreads and butterflies (P4.1, A97) ==",
         "Rolled at N = 5, each leg's own consecutive prices, chained by summing ($/bbl); 'unchanged' counts days "
         "using a settlement flagged unchanged (A56).",
         "series          days  unchanged  chained to the pull end"]
    for name, g in s.groupby("series", sort=False):
        L.append(f"{name:14s} {len(g):5d}  {int(g['unchanged'].sum()):9d}  {g['chained_usd_bbl'].iloc[-1]:+.2f}")
    return "\n".join(L)


def format_forward(f: pd.DataFrame) -> str:
    L = ["== Phase 4 forward values (P4.2, A98) ==",
         "Entry at the t+1 settlement, exit h ICE trading days after entry, on the rolled series (N = 5); "
         "outcomes only, never signals.",
         "horizon  values  blank  with a roll inside  with an unchanged settlement"]
    for h, g in f.groupby("horizon_days"):
        ok = g["fwd"].notna()
        L.append(f"{h:7d} {int(ok.sum()):7d} {int((~ok).sum()):6d} {int((g.loc[ok, 'rolls_in_window'] > 0).sum()):19d} "
                 f"{int(g.loc[ok, 'unchanged_in_window'].astype(bool).sum()):29d}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pull", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--rerun-backtest", action="store_true",
                    help="rerun the Phase 4 backtest (only when Max asks, A138, A139); off by default")
    args = ap.parse_args(argv)
    warnings = []
    try:
        run(args.pull, args.out_dir, rerun_backtest=args.rerun_backtest, warn=warnings.append)
    except DataError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        return 1
    print((Path(args.out_dir) / REPORT_NAME).read_text())
    for line in warnings:  # after the report, so the last lines on screen (A139 Q3)
        print(line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
