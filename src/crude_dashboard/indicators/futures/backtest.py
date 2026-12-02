"""Phase 4 backtest: pre-registration (P4.0), the seven hypotheses (P4.4) and costs (P4.5).
Decisions A95, definitions A96, results A100, A101.

The [backtest] block of config.toml is the pre-registration, fixed before any forward
return was computed. prereg_sha256 hashes its canonical JSON (keys sorted, dates as ISO
text), so comments can change but no value can without the pinned test failing.

For each hypothesis (A81, A91, D2): the signal on day t comes from a Phase 3 table; the
forward value is the P4.2 rolled forward value from the t+1 settlement (D11), scaled by
the M1 entry price for spreads, butterflies and the residual (D4). The evidence rule and
its statistics are in evaluation.py. Nothing is chosen from the results: context
horizons, the expanding-window robustness check, secondary series, the A62 splits and
the sensitivities are reported only. format_report (P4.6, A102) is the plain-English
report: its numbers come from the primary results or the config, and every sentence that
depends on a result is chosen from the verdicts, never written by hand. Costs (P4.5, D7,
A96): one tick ($0.01/bbl) per side per leg at entry, exit and both sides of every roll
inside the window; the mean net value at one tick is evidence rule 4; half a tick and two
ticks are reported only; the exchange fee is not included while its config input is empty.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import evaluation as ev
from crude_dashboard.indicators.futures import forward
from crude_dashboard.indicators.futures import runs

RESULT_COLUMNS = ["hypothesis", "role", "kind", "signal", "series", "window", "target", "predicted_sign",
                  "horizon_days", "part", "first_date", "last_date", "n", "n_positions", "n_nonoverlap",
                  "n_nonoverlap_positions",
                  "statistic", "raw", "hit_rate", "mean_gross", "mean_high_side", "mean_low_side", "mean_net",
                  "nw_se", "threshold", "shuffle_mean_abs", "split_date", "cost_ticks", "verdict"]
FEE_NOTE = "exchange fee not included, unconfirmed"
SIGNALS_USED = ("min_prior", "rolling_window", "tie_decimals", "rv_flag_z", "unusual_low", "unusual_high")
RETURNS_USED = ("roll_days_before_expiry",)


def prereg_payload(cfg: dict) -> dict:
    """The pre-registered values: [backtest] and the [signals] / [returns] values the
    results depend on."""
    return {"backtest": cfg["backtest"],
            "signals": {k: cfg["signals"][k] for k in SIGNALS_USED},
            "returns": {k: cfg["returns"][k] for k in RETURNS_USED}}


def prereg_sha256(cfg: dict) -> str:
    """SHA-256 of the canonical JSON of the pre-registration payload."""
    text = json.dumps(prereg_payload(cfg), sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fee_per_side(bt: dict):
    """The exchange fee in $/bbl per side per lot, or None when the input is empty (D7)."""
    f = bt["exchange_fee_usd_bbl_per_side"]
    if f == "":
        return None
    if isinstance(f, bool) or not isinstance(f, (int, float)) or f < 0:
        raise DataError(f"exchange_fee_usd_bbl_per_side must be empty or a non-negative number, got {f!r}")
    return float(f)


def _one(df: pd.DataFrame, what: str) -> pd.DataFrame:
    if df.empty:
        raise DataError(f"backtest: {what} is not in the Phase 3 tables")
    if df["date"].duplicated().any():
        raise DataError(f"backtest: {what} has duplicate days")
    return df.set_index("date")


def _side(p: pd.Series, low: float, high: float) -> pd.Series:
    return pd.Series(np.where(p.isna(), np.nan, np.where(p >= high, 1.0, np.where(p <= low, -1.0, 0.0))),
                     index=p.index)


def signal(spec: dict, series: str, window: str | None, t: dict, rv_flag_z: float) -> pd.DataFrame:
    """Per day: value (continuous) or side (event), pct_expanding (continuous, D13), b
    (relative value). Blank where the signal is not defined."""
    kind, sig = spec["kind"], spec["signal"]
    out = pd.DataFrame()
    if sig == "curve_shape":
        s = _one(t["shape"][t["shape"]["pair"] == series], f"curve shape {series}")
        e = _one(t["ext"][(t["ext"]["pair"] == series) & (t["ext"]["window"] == "expanding")], f"extremity {series}")
        out = pd.DataFrame({"value": s["spread_pct_m1"], "pct_expanding": e["percentile"]})
    elif sig == "extremity":
        e = _one(t["ext"][(t["ext"]["pair"] == series) & (t["ext"]["window"] == window)], f"extremity {series} {window}")
        out = pd.DataFrame({"value": _side(e["percentile"], spec["low"], spec["high"])})
    elif sig == "spread_momentum":
        m = t["mom"]
        m = _one(m[(m["pair"] == series) & (m["horizon_days"] == spec["signal_horizon"])],
                 f"{spec['signal_horizon']}-day spread momentum {series}")
        out = pd.DataFrame({"value": m["chg_pct_m1"], "pct_expanding": m["percentile_expanding"]})
    elif sig == "curvature":
        c = _one(t["cv"][t["cv"]["butterfly"] == series], f"curvature {series}")
        out = pd.DataFrame({"value": _side(c[f"percentile_{window}"], spec["low"], spec["high"])})
    elif sig == "relative_value":
        r = _one(t["rv"][t["rv"]["pair"] == series], f"relative value {series}")
        z = r["zscore"]
        out = pd.DataFrame({"value": np.where(z.isna(), np.nan, np.where(z > rv_flag_z, 1.0,
                                              np.where(z < -rv_flag_z, -1.0, 0.0))), "b": r["b"]}, index=r.index)
    elif sig == "price_momentum":
        p = t["pmom"]
        if kind == "event":
            a, b = spec["signal_horizons"]
            ra = _one(p[(p["series"] == series) & (p["horizon_days"] == a)], f"{a}-day price momentum {series}")
            rb = _one(p[(p["series"] == series) & (p["horizon_days"] == b)], f"{b}-day price momentum {series}")
            x, y = ra["ret_log_pct"], rb["ret_log_pct"]
            out = pd.DataFrame({"value": np.where(x.isna() | y.isna(), np.nan, np.where((x > 0) & (y > 0), 1.0,
                                                  np.where((x < 0) & (y < 0), -1.0, 0.0)))}, index=x.index)
        else:
            m = _one(p[(p["series"] == series) & (p["horizon_days"] == spec["signal_horizon"])],
                     f"{spec['signal_horizon']}-day price momentum {series}")
            out = pd.DataFrame({"value": m["ret_log_pct"], "pct_expanding": m["percentile_expanding"]})
    else:
        raise DataError(f"backtest: unknown signal {sig!r}")
    return out


def _rv_legs(pair: str):
    y, x = pair.split(" on ")
    return y, x


def target(spec: dict, series: str, fwd: pd.DataFrame, h: int, sig: pd.DataFrame) -> pd.DataFrame:
    """Per signal day: fwd (log % or % of M1), fwd_usd_bbl, abs_weight, rolls, unchanged,
    px_m1_entry, exit_date."""
    def rows(name):
        r = fwd[(fwd["series"] == name) & (fwd["horizon_days"] == h)]
        if r.empty:
            raise DataError(f"backtest: no {h}-day forward values for {name}")
        return r.set_index("date")
    if spec["target"] == "residual":
        y, x = _rv_legs(series)
        fy, fx = rows(y), rows(x)
        b = sig["b"].reindex(fy.index)
        usd = fy["fwd"] - b * fx["fwd"]
        out = pd.DataFrame({"fwd": 100 * usd / fy["px_m1_entry"], "fwd_usd_bbl": usd,
                            "abs_weight": 1 + (1 + b).abs() + b.abs(), "rolls_in_window": fy["rolls_in_window"],
                            "unchanged_in_window": fy["unchanged_in_window"].astype("boolean")
                            | fx["unchanged_in_window"].astype("boolean"),
                            "px_m1_entry": fy["px_m1_entry"], "px_held_entry": fy["px_held_entry"],
                            "unit": fy["unit"], "exit_date": fy["exit_date"]})
    else:
        r = rows(spec["target"])
        usd = r["unit"].iloc[0] == forward.UNIT_USD
        out = pd.DataFrame({"fwd": r["fwd_pct_m1"] if usd else r["fwd"],
                            "fwd_usd_bbl": r["fwd"] if usd else np.nan, "abs_weight": r["abs_weight"],
                            "rolls_in_window": r["rolls_in_window"],
                            "unchanged_in_window": r["unchanged_in_window"].astype("boolean"),
                            "px_m1_entry": r["px_m1_entry"], "px_held_entry": r["px_held_entry"],
                            "unit": r["unit"], "exit_date": r["exit_date"]})
    return out


def build_sample(spec: dict, series: str, window, t: dict, fwd: pd.DataFrame, h: int, days: list,
                 rv_flag_z: float, median_split: float) -> pd.DataFrame:
    """The hypothesis's sample at horizon h: days with a signal and a forward value."""
    sig = signal(spec, series, window, t, rv_flag_z)
    tg = target(spec, series, fwd, h, sig)
    df = sig.join(tg, how="inner")
    df = df[df["value"].notna() & df["fwd"].notna()].copy().rename_axis(None)
    pos_of = {d: i for i, d in enumerate(days)}
    df["date"] = df.index
    df["pos"] = [pos_of[d] for d in df.index]
    pred = spec["predicted_sign"]
    if spec["kind"] == "continuous":
        p = df["pct_expanding"]
        df["position"] = pred * np.where(p.isna(), 0.0, np.where(p > median_split, 1.0,
                                                                np.where(p < median_split, -1.0, 0.0)))
    else:
        df["position"] = pred * df["value"]
    return df.sort_values("date").reset_index(drop=True)


def costs(df: pd.DataFrame, ticks: float, tick: float, fee) -> pd.Series:
    """Cost per observation in the forward value's units (D7, A96)."""
    sides = 2 + 2 * df["rolls_in_window"].astype("float64")
    per_side = ticks * tick + (fee or 0.0)
    usd = sides * df["abs_weight"].astype("float64") * per_side
    base = df["px_held_entry"].where(df["unit"] == forward.UNIT_LOG, df["px_m1_entry"])  # A96
    return 100 * usd / base


def net(df: pd.DataFrame, ticks: float, tick: float, fee) -> pd.Series:
    held = df["position"] != 0
    return (df["position"] * df["fwd"] - costs(df, ticks, tick, fee)).where(held)


def excluded(df: pd.DataFrame, start, end) -> pd.Series:
    """Signal day on or before end with its exit on or after start (A96, evaluation.excluded)."""
    return ev.excluded(df["date"], df["exit_date"], start, end).set_axis(df.index)


def _row(hid, role, spec, series, window, h, part, summ, **kw) -> dict:
    r = dict.fromkeys(RESULT_COLUMNS)
    r.update(hypothesis=hid, role=role, kind=spec["kind"], signal=spec["signal"], series=series, window=window,
             target=spec["target"], predicted_sign=spec["predicted_sign"], horizon_days=h, part=part)
    if summ is not None:
        r.update(n=summ["n"], n_positions=summ["n_positions"], n_nonoverlap=summ["n_nonoverlap"],
                 n_nonoverlap_positions=summ["n_nonoverlap_positions"],
                 statistic=summ["statistic"], raw=summ["raw"], hit_rate=summ["hit_rate"],
                 mean_gross=summ["mean_signed"], first_date=summ.get("first_date"), last_date=summ.get("last_date"),
                 mean_high_side=summ.get("mean_high_side"), mean_low_side=summ.get("mean_low_side"))
    r.update(kw)
    return r


def _summ(kind, df, h, pred):
    s = ev.part_summary(kind, df, h, pred)
    s["first_date"] = df["date"].iloc[0] if len(df) else None
    s["last_date"] = df["date"].iloc[-1] if len(df) else None
    return s


def run(cfg: dict, t: dict, fwd: pd.DataFrame, days: list) -> tuple:
    """(results table, per-hypothesis primary dicts) for the pre-registered family."""
    bt = cfg["backtest"]
    if len(bt["hypotheses"]) != bt["family_size"]:
        raise DataError(f"backtest: {len(bt['hypotheses'])} hypotheses configured, family size {bt['family_size']}")
    h0, fee, tick = bt["primary_horizon"], fee_per_side(bt), bt["tick_usd_bbl"]
    zf, ms = cfg["signals"]["rv_flag_z"], bt["median_split"]
    rows, primary = [], {}
    for spec in bt["hypotheses"]:
        k = int(spec["id"][1:])  # k = 1..7 from the id (A96)
        hid, ser, win, kind, pred = spec["id"], spec["series"], spec.get("window"), spec["kind"], spec["predicted_sign"]
        df = build_sample(spec, ser, win, t, fwd, h0, days, zf, ms)
        if df.empty:
            raise DataError(f"backtest {hid}: empty sample")
        excl = excluded(df, bt["exclude_start"], bt["exclude_end"])
        r = ev.evaluate(kind, df[["date", "pos", "value", "fwd", "position"]], h0, pred, excl,
                        net(df, bt["cost_ticks_per_side"], tick, fee), bt["shuffle_draws"], bt["shuffle_seed"], k,
                        bt["family_alpha"], bt["family_size"], bt["min_nonoverlap"])
        cut = ev.halves(len(df))
        parts = {"full": df, "first half": df.iloc[:cut], "second half": df.iloc[cut:],
                 "without Mar-Jun 2020": df[~excl.to_numpy()]}
        for part, d in parts.items():
            extra = {}
            if part == "full":
                extra = dict(mean_net=r["mean_net"], nw_se=r["nw_se"], threshold=r["threshold"],
                             shuffle_mean_abs=r["shuffle_mean_abs"], split_date=r["split_date"],
                             cost_ticks=bt["cost_ticks_per_side"], verdict=r["verdict"])
            rows.append(_row(hid, "primary", spec, ser, win, h0, part, _summ(kind, d, h0, pred), **extra))
        for ticks in bt["cost_ticks_sensitivity"]:  # P4.5, D7: reported only
            nv = net(df, ticks, tick, fee)
            rows.append(_row(hid, "cost sensitivity", spec, ser, win, h0, "full", _summ(kind, df, h0, pred),
                             mean_net=float(nv[df["position"] != 0].mean()), cost_ticks=ticks))
        keep = ~df["unchanged_in_window"].fillna(False).astype(bool)
        rows.append(_row(hid, "unchanged sensitivity", spec, ser, win, h0, "without unchanged settlements",
                         _summ(kind, df[keep.to_numpy()], h0, pred)))
        a, b = bt["a62_rule_change"]
        y = bt["a62_year"]
        for part, m in ((f"before {a}", df["date"] < a), (f"after {b}", df["date"] > b),
                        (f"in {y}", df["date"].map(lambda d: d.year == y)),
                        (f"outside {y}", df["date"].map(lambda d: d.year != y))):
            sub = df[m.to_numpy()]
            rows.append(_row(hid, "A62 split", spec, ser, win, h0, part, _summ(kind, sub, h0, pred) if len(sub) else None))
        for h in bt["context_horizons"]:
            dh = build_sample(spec, ser, win, t, fwd, h, days, zf, ms)
            rows.append(_row(hid, "context horizon", spec, ser, win, h, "full", _summ(kind, dh, h, pred)))
        held = df.loc[df["position"] != 0, "date"]
        primary[hid] = {**r, "n_sample": len(df), "first_date": df["date"].iloc[0], "last_date": df["date"].iloc[-1],
                        "first_position_date": held.iloc[0] if len(held) else None, "spec": spec}
    for sec in bt.get("secondary", []):
        spec = next(x for x in bt["hypotheses"] if x["id"] == sec["of"])
        targets = [(s, spec["window"] if "window" in spec else None) for s in sec["series"]]
        if "robustness_window" in sec:
            targets = [(spec["series"], sec["robustness_window"])] + targets
        for ser, win in targets:
            sp = dict(spec)
            if sp["target"] == spec["series"]:  # a spread, butterfly or pair target follows its series
                sp["target"] = ser
            role = "robustness" if ser == spec["series"] else "secondary"
            df = build_sample(sp, ser, win, t, fwd, h0, days, zf, ms)
            cut = ev.halves(len(df))
            for part, d in (("full", df), ("first half", df.iloc[:cut]), ("second half", df.iloc[cut:])):
                rows.append(_row(spec["id"], role, sp, ser, win, h0, part, _summ(spec["kind"], d, h0, spec["predicted_sign"]),
                                 split_date=df["date"].iloc[cut] if part == "full" and len(df) else None))
    out = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    for c in ("n", "n_positions", "n_nonoverlap", "n_nonoverlap_positions", "horizon_days", "predicted_sign"):
        out[c] = out[c].astype("Int64")
    return out, primary


def _f(x, fmt="+.4f"):
    return "blank" if x is None or (isinstance(x, float) and math.isnan(x)) or pd.isna(x) else format(x, fmt)


def _same_run(run: runs.RunLabel, verdicts: dict) -> None:
    """The run label must describe these results, or its text would name the wrong verdicts."""
    if run.verdicts != verdicts:
        raise DataError(f"run label verdicts {run.verdicts} are not the results' {verdicts}")


def _label_fits(run: runs.RunLabel, cfg: dict) -> None:
    """Defence in depth (A139 Q4). The build stops on a changed pre-registration SHA-256 and this module has no
    entry point of its own, but a direct call with changed settings must still never say "nothing tuned": the
    label must be an exploratory run exactly when these settings' SHA-256 is not A100's, and a frozen label
    (no rerun, A139) describes no results at all."""
    if run.kind == runs.FROZEN:
        raise DataError("a frozen label (A100 as recorded, no rerun) cannot label backtest results (A139)")
    differs = prereg_sha256(cfg) != cfg["prereg_run"]["prereg_sha256"]
    if differs != (run.kind == runs.SPEC_DIFFERS):
        raise DataError(f"run label '{run.kind}' does not fit these settings: their pre-registration SHA-256 "
                        f"{'differs from' if differs else 'equals'} A100's, so the run is "
                        f"{'an exploratory run, never nothing tuned' if differs else 'not exploratory'} (A138, A139)")


def format_section(res: pd.DataFrame, primary: dict, cfg: dict, sha: str, *, run: runs.RunLabel) -> str:
    """The validation report's Phase 4 section; run says which run its verdicts come from (A138)."""
    _label_fits(run, cfg)
    bt = cfg["backtest"]
    _same_run(run, {hid: r["verdict"] for hid, r in primary.items()})
    L = ["== Phase 4 backtest: the seven pre-registered hypotheses (P4.4, A95, A96) ==",
         f"Run: {runs.short(run)}.",
         f"Pre-registration SHA-256 {sha}. Primary horizon {bt['primary_horizon']} ICE trading days; entry at the "
         f"t+1 settlement; {bt['shuffle_draws']:,} block shuffles; threshold the "
         f"{100 * (1 - bt['family_alpha'] / bt['family_size']):.2f}th percentile of |shuffled|.",
         "Statistic > 0 means the predicted direction (predicted sign x Spearman, or the signed event mean, "
         "log % or % of M1).",
         "id  kind        statistic  threshold  full/1st/2nd/ex-2020  n  non-overlap (1st/2nd)  hit   net     verdict"]
    for hid, r in primary.items():
        ok = "/".join("+" if r["direction_ok"][k] else "-" for k in ("full", "first", "second", "excluded"))
        L.append(f"{hid:3s} {r['spec']['kind']:10s} {_f(r['full']['statistic']):>9s} {_f(r['threshold'], '.4f'):>9s}  "
                 f"{ok:20s} {r['full']['n']:5d} {r['full']['n_nonoverlap']:4d} ({r['first']['n_nonoverlap']}/"
                 f"{r['second']['n_nonoverlap']})  {_f(r['full']['hit_rate'], '.3f')} {_f(r['mean_net'])}  {r['verdict']}")
    L.append(f"Costs: {bt['cost_ticks_per_side']} tick(s) of ${bt['tick_usd_bbl']}/bbl per side per leg; "
             + (FEE_NOTE if fee_per_side(bt) is None else f"exchange fee ${fee_per_side(bt)}/bbl per side included") + ".")
    L.append("Mean gross and net value per position (log % or % of M1) by cost per side per leg (P4.5):")
    L.append("id  gross     " + "  ".join(f"net {t:g} tick" for t in sorted([bt["cost_ticks_per_side"],
                                                                              *bt["cost_ticks_sensitivity"]])))
    for hid, r in primary.items():
        c = res[(res["hypothesis"] == hid) & (res["role"] == "cost sensitivity")].set_index("cost_ticks")["mean_net"]
        nets = {bt["cost_ticks_per_side"]: r["mean_net"], **c.to_dict()}
        L.append(f"{hid:3s} {_f(r['mean_gross']):>8s}  " + "  ".join(f"{_f(nets[t]):>10s}" for t in sorted(nets)))
    L.append(f"Rows in the results file: {len(res):,} (primary, context horizons, robustness, secondary, A62 splits, "
             "cost and unchanged sensitivity; only primary full-sample rows carry a verdict).")
    return "\n".join(L)


# P4.6: the plain-English report (A102)
NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
SHORT_NAME = {"curve_shape": "curve shape", "extremity": "spread extremity", "spread_momentum": "spread momentum",
              "curvature": "curvature", "relative_value": "relative value"}
# the sign each plain-English sentence below is written for; any other sign stops the report
WORDED_SIGN = {"curve_shape": 1, "extremity": -1, "spread_momentum": 1, "curvature": -1, "relative_value": -1,
               "price_momentum": 1}


def _name(spec: dict) -> str:
    if spec["signal"] == "price_momentum":
        return "price momentum" if spec["series"] == "M1" else "front vs back"
    return SHORT_NAME[spec["signal"]]


def _unit(spec: dict) -> str:
    return "log %" if spec["target"] == "M1" else "% of M1"


def _what(spec: dict, h: int, z: float) -> str:
    sig, ser = spec["signal"], spec["series"]
    if WORDED_SIGN.get(sig) != spec["predicted_sign"]:
        raise DataError(f"report {spec['id']}: no plain-English wording for {sig} with predicted sign "
                        f"{spec['predicted_sign']}")
    if sig == "curve_shape":
        return (f"a higher {ser} spread (as % of M1) is followed by a higher rolled {spec['target']} return over "
                f"the next {h} days")
    if sig == "extremity":
        return (f"when the {ser} spread's {spec['window']} percentile is {spec['high']:.2f} or above, the rolled "
                f"spread falls over the next {h} days, and when it is {spec['low']:.2f} or below, it rises")
    if sig == "spread_momentum":
        return (f"a rise in the rolled {ser} spread over {spec['signal_horizon']} days is followed by a further "
                f"rise over the next {h} days")
    if sig == "curvature":
        return (f"an unusual {ser} butterfly ({spec['window']} percentile {spec['high']:.2f} or above, or "
                f"{spec['low']:.2f} or below) moves back towards its median over the next {h} days")
    if sig == "relative_value":
        return (f"when the {ser} relative-value z-score is above {z:g}, the residual falls over the next {h} days, "
                f"and when it is below -{z:g}, it rises")
    if "signal_horizons" in spec:
        a, b = spec["signal_horizons"]
        return (f"when the {a}-day and {b}-day rolled {ser} returns are both positive (or both negative), the "
                f"next {h} days' rolled {spec['target']} return has the same sign")
    return (f"a larger {spec['signal_horizon']}-day rolled {ser.replace('-', ' minus ')} return (the front "
            f"outperforming the back) is followed by a rise in the rolled {spec['target']} spread over the next "
            f"{h} days")


def _d(x) -> str:
    return "blank" if x is None or pd.isna(x) else f"{pd.Timestamp(x):%d %b %Y}"


def format_report(res: pd.DataFrame, primary: dict, cfg: dict, sha: str, source: str | None = None, *,
                  run: runs.RunLabel) -> str:
    """The P4.6 plain-English results report (A102). Its run line and verdict line say which run every
    figure comes from: the pre-registered run (A100) or an extended-sample check (PLAN L3, A138)."""
    _label_fits(run, cfg)
    bt = cfg["backtest"]
    h0, fam, tick, ticks = bt["primary_horizon"], bt["family_size"], bt["tick_usd_bbl"], bt["cost_ticks_per_side"]
    fam_w = NUMBER_WORDS.get(fam, str(fam))
    thr_pct = 100 * (1 - bt["family_alpha"] / fam)
    z = cfg["signals"]["rv_flag_z"]
    verdicts = {hid: r["verdict"] for hid, r in primary.items()}
    _same_run(run, verdicts)
    sup = [hid for hid, v in verdicts.items() if v == ev.SUPPORTED]
    opp = [hid for hid, v in verdicts.items() if v == ev.OPPOSITE]
    if not sup:
        lead = f"Verdict ({runs.lead_label(run)}): none of the {fam_w} pre-registered hypotheses is supported."
    else:
        lead = (f"Verdict ({runs.lead_label(run)}): {len(sup)} of the {fam_w} pre-registered hypotheses "
                f"{'is' if len(sup) == 1 else 'are'} "
                f"supported ({', '.join(sup)}).")
    nn = sorted((r["full"]["n_nonoverlap"], hid) for hid, r in primary.items())
    cont = [hid for hid, r in primary.items() if r["spec"]["kind"] == "continuous"]
    evts = [hid for hid, r in primary.items() if r["spec"]["kind"] == "event"]
    logs = [hid for hid, r in primary.items() if _unit(r["spec"]) == "log %"]
    whats = {hid: _what(r["spec"], h0, z) for hid, r in primary.items()}
    L = ["Brent futures Phase 4 backtest: the results in plain English (P4.6, A102)", "=" * 72, "", runs.run_line(run),
         "", lead, ""]
    if opp:
        L += [f"Opposite to prediction, not supported: {', '.join(opp)}.", ""]
    L += ["What \"not supported\" means and does not mean",
          f"- It means the effect did not pass the evidence rule fixed before any result was computed (A95): the "
          f"predicted sign in the full sample, both halves and without March-June 2020; larger than block-shuffled "
          f"data at the {thr_pct:.2f}th percentile ({bt['family_alpha']:g}/{fam} for a family of {fam}); at least "
          f"{bt['min_nonoverlap']} independent observations in the full sample and in each half; and a positive "
          "mean after costs.",
          f"- It does not mean that no relationship exists. The evidence is the number of independent "
          f"(non-overlapping) {h0}-day windows: at most {nn[-1][0]} ({nn[-1][1]}) and as few as {nn[0][0]} "
          f"({nn[0][1]}); " + ", ".join(f"{hid} {r['full']['n_nonoverlap']}" for hid, r in primary.items())
          + ". With samples this size the test could miss a modest real effect: to pass, an effect had to be "
          "larger than its threshold in the table, and a real effect smaller than that would fail about half the "
          "time or more. The result is not proof that no relationship exists.", "",
          f"{'Hypothesis':<21s}{'Statistic':>9s}{'Threshold':>11s}{'Non-overlap n':>15s}    "
          f"{'Net at ' + format(ticks, 'g') + ' tick':<17s}Verdict"]
    for hid, r in primary.items():
        sp = r["spec"]
        L.append(f"{hid + ' ' + _name(sp):<22s}{_f(r['full']['statistic']):>8s}{_f(r['threshold'], '.4f'):>11s}"
                 f"{r['full']['n_nonoverlap']:>15d}    {_f(r['mean_net']):>7s} {_unit(sp):<8s} {r['verdict']}")
    L += ["- Statistic: the size of the effect, positive when it goes the predicted way. For a continuous signal "
          f"({', '.join(cont)}) it is the Spearman rank correlation between the signal and the next {h0} days' "
          f"move, times the predicted sign; for an event ({', '.join(evts)}) it is the mean {h0}-day move after an "
          "event day in the predicted direction, in the unit shown for its net result.",
          f"- Threshold: the {thr_pct:.2f}th percentile of the absolute statistic over {bt['shuffle_draws']:,} "
          f"versions with the signal shuffled in blocks of {h0} consecutive signal days; the statistic has to be "
          "above it to pass.",
          f"- Non-overlapping n: the number of signal days at least {h0} ICE trading days apart (event days for "
          "events), the count of independent observations behind the statistic. For continuous signals the net "
          "figure rests on its non-overlapping positions, the same number or fewer (in the sample lines below).",
          f"- Net at {ticks:g} tick: the mean result per one-lot position after {ticks:g} tick (${tick:g}/bbl) per "
          f"side per leg, in log % of the held M1 price ({', '.join(logs)}) or % of the M1 price (others); "
          f"{FEE_NOTE if fee_per_side(bt) is None else 'exchange fee included'}.",
          "- Verdict: the evidence rule above (A95, A99).", "",
          "What each hypothesis predicted, and its sample (signal days with a known " + str(h0) + "-day outcome)"]
    for hid, r in primary.items():
        f, kind = r["full"], r["spec"]["kind"]
        ln = (f"- {hid} {_name(r['spec'])}: {whats[hid]}. Sample {_d(r['first_date'])} to {_d(r['last_date'])}, "
              f"{f['n']:,} signal days")
        if kind == "continuous":
            ln += (f"; the correlation uses the whole sample, one-lot positions from {_d(r['first_position_date'])} "
                   f"(the first expanding percentile), {f['n_positions']:,} positions, "
                   f"{f['n_nonoverlap_positions']} of them non-overlapping")
        else:
            ln += f"; {f['n_positions']:,} event days, the first on {_d(r['first_position_date'])}"
        L.append(ln + f"; halves split on {_d(r['split_date'])}.")
    if cont:
        y0 = sorted({pd.Timestamp(primary[h]["first_date"]).year for h in cont})
        y1 = sorted({pd.Timestamp(primary[h]["first_position_date"]).year for h in cont
                     if primary[h]["first_position_date"] is not None})
        L.append(f"- So for {', '.join(cont)} the correlations start in {' and '.join(map(str, y0))} but the one-lot "
                 f"positions start in {' and '.join(map(str, y1))}.")
    L += ["", "Costs and positions",
          f"- {ticks:g} tick (${tick:g}/bbl) per side per leg at entry, exit and both sides of every roll inside the "
          f"window; half a tick and two ticks are in futures_backtest.csv as sensitivity. "
          + (FEE_NOTE[0].upper() + FEE_NOTE[1:] if fee_per_side(bt) is None else "Exchange fee included") + ".",
          f"- One-lot rule (D13): for {', '.join(cont)}, on each signal day with an expanding percentile a new "
          f"one-lot position is opened in the predicted direction if the percentile is above {bt['median_split']:g} "
          f"and the other way if below (none at exactly {bt['median_split']:g}), entered at the next day's "
          f"settlement, held {h0} ICE trading days and charged the costs above, so positions on consecutive days "
          "overlap and every figure is a mean per position; event hypotheses open one such position in the "
          "predicted direction on each event day.", "",
          "Caveats"]
    shuffle = (f"- The block shuffle is slightly narrower than the true noise for a persistent signal with "
               f"overlapping {h0}-day outcomes (reviewer simulation, A99), so a pass would be weaker evidence than "
               f"{bt['family_alpha']:g}/{fam} suggests.")
    if not sup and not opp:
        shuffle += (" This does not change any verdict: a narrower null makes an effect easier to pass, and none "
                    "passed.")
    L += [shuffle,
          f"- Overlap: {h0}-day windows starting on consecutive days share most of their days, so the evidence is "
          "the non-overlapping n, not the number of signal days.",
          "- In-sample only: one pull, no out-of-sample test. Nothing was changed after the results were seen (A95).",
          "- Claude's definitions for Max to check (A96, A99, A101): one-lot positions start at the first expanding "
          "percentile while the correlation uses the whole sample; event statistics pool both sides; a strong "
          "opposite effect (D1) is one beyond the same shuffle threshold; the secondary series are Claude's "
          "selection.", "",
          f"Pre-registration SHA-256 {sha} (A96)." + (f" Source: {source}." if source else ""), ""]
    if not sup and not opp:
        L.append("What this means for the dashboard: the futures indicator reports curve state and relative value "
                 "descriptively, and its directional assessment says \"no evidence\".")
    elif not sup:
        L.append(f"What this means for the dashboard: no hypothesis is supported, but {', '.join(opp)} came out "
                 "opposite to prediction; Max decides in Phase 5 what the directional assessment says.")
    else:
        L.append(f"What this means for the dashboard: {', '.join(sup)} passed and could inform a directional "
                 "assessment; Max decides how in Phase 5.")
    return "\n".join(L)
