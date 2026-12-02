"""P4.4-P4.5 hypothesis runs and costs (A95, A96) on SYNTHETIC tables built by hand
(made-up signals and forward values on made-up days). No market data."""
import copy
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import backtest, evaluation as ev, forward, loader

N = 400
DAYS = [date(2001, 1, 1) + timedelta(i) for i in range(N)]
H = 20


def syn_tables(seed=0):
    """SYNTHETIC Phase 3 tables with the columns backtest reads."""
    rng = np.random.default_rng(seed)
    x = pd.Series(rng.normal(size=N)).rolling(10, min_periods=1).mean().to_numpy()
    pct = pd.Series(x).rank(pct=True).to_numpy()
    pct[:50] = np.nan
    pairs = ("M1-M6", "M1-M12")
    shape = pd.concat([pd.DataFrame({"date": DAYS, "pair": p, "spread_pct_m1": x}) for p in pairs], ignore_index=True)
    roll = 1 - pct  # SYNTHETIC: the rolling window differs from the expanding one
    ext = pd.concat([pd.DataFrame({"date": DAYS, "pair": p, "window": w, "percentile": v})
                     for p in pairs for w, v in (("expanding", pct), ("rolling", roll))], ignore_index=True)
    mom = pd.concat([pd.DataFrame({"date": DAYS, "pair": p, "horizon_days": 20, "chg_pct_m1": x,
                                   "percentile_expanding": pct}) for p in pairs], ignore_index=True)
    cv = pd.DataFrame({"date": DAYS, "butterfly": "M5-2M6+M7", "percentile_rolling": roll, "percentile_expanding": pct})
    z = 3 * x
    z[60:64] = [2.0, 2.0001, -2.0, -2.0001]  # strict |z| > 2 (A92)
    rv = pd.DataFrame({"date": DAYS, "pair": "M3-M6 on M6-M9", "zscore": z, "b": 0.5 + 0.001 * np.arange(N)})
    pm = pd.concat([pd.DataFrame({"date": DAYS, "series": s, "horizon_days": h, "ret_log_pct": x + 0.01 * h,
                                  "percentile_expanding": pct}) for s in ("M1", "M1-M12") for h in (20, 60)],
                   ignore_index=True)
    return {"shape": shape, "ext": ext, "mom": mom, "cv": cv, "rv": rv, "pmom": pm}, x


def syn_fwd(x, beta=1.0, seed=1, horizons=(1, 5, 10, 20, 40, 60), unchanged_at=()):
    """SYNTHETIC forward table: fwd = beta * signal + noise, blank for the last h + 1 days."""
    rng = np.random.default_rng(seed)
    recs = []
    for name, unit in (("M1", "log_pct"), ("M1-M6", "usd_bbl"), ("M5-2M6+M7", "usd_bbl"),
                       ("M3-M6", "usd_bbl"), ("M6-M9", "usd_bbl"), ("M1-M12", "usd_bbl")):
        for h in horizons:
            for i, d in enumerate(DAYS):
                ok = i + 1 + h < N
                f = beta * x[i] + 0.3 * rng.normal() if ok else np.nan
                recs.append({"date": d, "series": name, "unit": unit, "horizon_days": h,
                             "entry_date": DAYS[i + 1] if ok else None, "exit_date": DAYS[i + 1 + h] if ok else None,
                             "fwd": f, "px_m1_entry": 50.0 if ok else np.nan,
                             "px_held_entry": (49.0 if unit == "log_pct" else np.nan) if ok else np.nan,
                             "fwd_pct_m1": 100 * f / 50.0 if ok and unit == "usd_bbl" else np.nan,
                             "rolls_in_window": 1 if ok else pd.NA,
                             "unchanged_in_window": (i in unchanged_at) if ok else None,
                             "abs_weight": {"M1": 1.0, "M5-2M6+M7": 4.0}.get(name, 2.0),
                             "outcome_available_from": None})
    f = pd.DataFrame(recs, columns=forward.FORWARD_COLUMNS)
    f["rolls_in_window"] = f["rolls_in_window"].astype("Int64")
    return f


def syn_cfg(draws=200):
    cfg = copy.deepcopy(loader.load_config())
    bt = cfg["backtest"]
    bt.update(shuffle_draws=draws, exclude_start=date(2001, 6, 1), exclude_end=date(2001, 6, 30),
              a62_rule_change=[date(2001, 5, 1), date(2001, 5, 10)], a62_year=2001)
    # SYNTHETIC tables carry only M1-M6 and M1-M12, so the secondary lists are cut to them
    bt["secondary"] = [{"of": "H1", "series": ["M1-M12"]},
                       {"of": "H2", "series": ["M1-M12"], "robustness_window": "expanding"},
                       {"of": "H4", "series": [], "robustness_window": "expanding"}]
    return cfg


def spec(hid):
    return next(x for x in loader.load_config()["backtest"]["hypotheses"] if x["id"] == hid)


def test_sample_entry_and_positions_continuous():
    t, x = syn_tables()
    f = syn_fwd(x)
    s = backtest.build_sample(spec("H1"), "M1-M6", None, t, f, H, DAYS, 2.0, 0.5)
    assert len(s) == N - H - 1                      # every day with a forward value
    assert s["value"].tolist() == pytest.approx(list(x[:N - H - 1]))
    p = t["ext"][(t["ext"]["window"] == "expanding") & (t["ext"]["pair"] == "M1-M6")]["percentile"].to_numpy()[:N - H - 1]
    want = np.where(np.isnan(p), 0, np.where(p > 0.5, 1, np.where(p < 0.5, -1, 0)))
    assert s["position"].tolist() == want.tolist()  # D13: none before the expanding percentile


def test_event_sides_and_predicted_sign():
    t, x = syn_tables()
    f = syn_fwd(x)
    s = backtest.build_sample(spec("H2"), "M1-M6", "rolling", t, f, H, DAYS, 2.0, 0.5)
    p = t["ext"][(t["ext"]["window"] == "rolling") & (t["ext"]["pair"] == "M1-M6")].set_index("date")["percentile"].reindex(s["date"]).to_numpy()
    e = t["ext"][(t["ext"]["window"] == "expanding") & (t["ext"]["pair"] == "M1-M6")].set_index("date")["percentile"].reindex(s["date"]).to_numpy()
    assert not (np.where(e >= 0.9, 1, np.where(e <= 0.1, -1, 0)) == s["value"].to_numpy()).all()  # not the expanding one
    assert (s["value"].to_numpy() == np.where(p >= 0.9, 1, np.where(p <= 0.1, -1, 0))).all()
    assert (s["position"] == -s["value"]).all()     # H2 predicts reversion: high side -> short
    assert s["pos"].iloc[0] == 50                   # blank percentiles are outside the sample


def test_h6_needs_both_returns_to_agree():
    t, x = syn_tables()
    s = backtest.build_sample(spec("H6"), "M1", None, t, syn_fwd(x), H, DAYS, 2.0, 0.5)
    a, b = x + 0.2, x + 0.6
    i = s["pos"].to_numpy()
    want = np.where((a[i] > 0) & (b[i] > 0), 1, np.where((a[i] < 0) & (b[i] < 0), -1, 0))
    assert s["value"].tolist() == want.tolist()


def test_residual_target_uses_b_on_the_signal_day():
    t, x = syn_tables()
    f = syn_fwd(x)
    s = backtest.build_sample(spec("H5"), "M3-M6 on M6-M9", None, t, f, H, DAYS, 2.0, 0.5)
    r = s.iloc[10]
    g = f[f["horizon_days"] == H].set_index(["series", "date"])
    b = 0.5 + 0.001 * DAYS.index(r["date"])  # SYNTHETIC b varies by day: the signal day's is used
    usd = g.loc[("M3-M6", r["date"]), "fwd"] - b * g.loc[("M6-M9", r["date"]), "fwd"]
    assert r["fwd_usd_bbl"] == pytest.approx(usd, abs=1e-12) and r["fwd"] == pytest.approx(100 * usd / 50)
    assert r["abs_weight"] == pytest.approx(1 + (1 + b) + b)  # M3 - (1 + b) M6 + b M9


def test_h5_sides_are_strict_at_2():
    t, x = syn_tables()
    s = backtest.build_sample(spec("H5"), "M3-M6 on M6-M9", None, t, syn_fwd(x), H, DAYS, 2.0, 0.5).set_index("pos")
    assert s.loc[60:63, "value"].tolist() == [0, 1, 0, -1]
    assert s.loc[60:63, "position"].tolist() == [0, -1, 0, 1]  # predicted reversion


def test_costs_count_sides_per_leg_and_rolls():
    """One roll inside the window: 4 sides; a butterfly has |weights| 4; one tick $0.01."""
    """The outright's base is the held M1 contract's entry price (79 here), not the rank M1."""
    df = pd.DataFrame({"rolls_in_window": pd.array([1, 0], dtype="Int64"), "abs_weight": [4.0, 1.0],
                       "px_m1_entry": [50.0, 80.0], "px_held_entry": [np.nan, 79.0],
                       "unit": ["usd_bbl", "log_pct"], "position": [1, -1], "fwd": [1.0, 1.0]})
    c = backtest.costs(df, 1.0, 0.01, None)
    assert c.tolist() == pytest.approx([100 * 4 * 4 * 0.01 / 50, 100 * 2 * 1 * 0.01 / 79])
    assert backtest.net(df, 1.0, 0.01, None).tolist() == pytest.approx([1 - c[0], -1 - c[1]])
    assert backtest.costs(df, 1.0, 0.01, 0.002).tolist() == pytest.approx(
        [100 * 4 * 4 * 0.012 / 50, 100 * 2 * 1 * 0.012 / 79])


def test_fee_input():
    assert backtest.fee_per_side({"exchange_fee_usd_bbl_per_side": ""}) is None
    assert backtest.fee_per_side({"exchange_fee_usd_bbl_per_side": 0.0013}) == 0.0013
    with pytest.raises(DataError, match="exchange_fee"):
        backtest.fee_per_side({"exchange_fee_usd_bbl_per_side": "1.25"})


def test_excluded_window_uses_signal_day_and_exit():
    df = pd.DataFrame({"date": [date(2020, 2, 1), date(2020, 2, 3), date(2020, 7, 1)],
                       "exit_date": [date(2020, 2, 28), date(2020, 3, 2), date(2020, 7, 29)]})
    assert backtest.excluded(df, date(2020, 3, 1), date(2020, 6, 30)).tolist() == [False, True, False]


def test_run_family_of_seven_rows_and_verdicts():
    t, x = syn_tables()
    res, prim = backtest.run(syn_cfg(), t, syn_fwd(x), DAYS)
    assert list(res.columns) == backtest.RESULT_COLUMNS
    assert list(prim) == [f"H{i}" for i in range(1, 8)]
    p = res[(res["role"] == "primary") & (res["part"] == "full")]
    assert len(p) == 7 and p["verdict"].notna().all() and (p["horizon_days"] == 20).all()
    assert res[res["role"] != "primary"]["verdict"].isna().all()  # only the primary rows get a verdict
    assert set(res[res["role"] == "context horizon"]["horizon_days"]) == {1, 5, 10, 40, 60}
    assert set(res["role"]) == {"primary", "cost sensitivity", "unchanged sensitivity", "A62 split",
                                "context horizon", "secondary", "robustness"}
    e = res[(res["role"] == "primary") & (res["part"] == "full") & (res["kind"] == "event")]
    assert e["mean_high_side"].notna().all() and e["mean_low_side"].notna().all()


def test_run_planted_effect_continuous_supported_events_insufficient():
    """SYNTHETIC forward = signal + noise: the continuous hypotheses H1, H3, H7 (predicted +)
    are supported. The event hypotheses have too few events in 400 SYNTHETIC days."""
    t, x = syn_tables()
    res, prim = backtest.run(syn_cfg(), t, syn_fwd(x, beta=1.0), DAYS)
    for h in ("H1", "H3", "H7"):
        assert prim[h]["verdict"] == ev.SUPPORTED, (h, prim[h]["verdict"])
    for h in ("H2", "H4", "H5"):
        assert prim[h]["verdict"] == ev.INSUFFICIENT, (h, prim[h]["verdict"])


def test_unchanged_sensitivity_drops_flagged_windows():
    t, x = syn_tables()
    res, _ = backtest.run(syn_cfg(), t, syn_fwd(x, unchanged_at=set(range(100, 110))), DAYS)
    u = res[(res["role"] == "unchanged sensitivity") & (res["hypothesis"] == "H1")].iloc[0]
    full = res[(res["role"] == "primary") & (res["part"] == "full") & (res["hypothesis"] == "H1")].iloc[0]
    assert full["n"] - u["n"] == 10


def test_family_size_mismatch_stops():
    t, x = syn_tables()
    cfg = syn_cfg()
    cfg["backtest"]["hypotheses"] = cfg["backtest"]["hypotheses"][:6]
    with pytest.raises(DataError, match="family size"):
        backtest.run(cfg, t, syn_fwd(x), DAYS)


def test_missing_signal_series_stops():
    t, x = syn_tables()
    t["cv"] = t["cv"].assign(butterfly="M1-2M2+M3")
    with pytest.raises(DataError, match="M5-2M6\\+M7"):
        backtest.run(syn_cfg(), t, syn_fwd(x), DAYS)


def test_truncate_and_recompute_sample():
    """A sample built from tables cut at day 300 equals the full sample's rows whose exit is
    on or before the cut (the signal uses data to t only; the forward value is an outcome)."""
    t, x = syn_tables()
    f = syn_fwd(x)
    full = backtest.build_sample(spec("H1"), "M1-M6", None, t, f, H, DAYS, 2.0, 0.5)
    cut = DAYS[300]
    tc = {k: v[v["date"] <= cut] for k, v in t.items()}
    fc = f[f["date"] <= cut].copy()
    late = fc["exit_date"].map(lambda d: d is None or d > cut)
    fc.loc[late, ["fwd", "fwd_pct_m1"]] = np.nan
    part = backtest.build_sample(spec("H1"), "M1-M6", None, tc, fc, H, DAYS[:301], 2.0, 0.5)
    want = full[full["date"].map(lambda d: DAYS.index(d) + 1 + H <= 300)].reset_index(drop=True)
    pd.testing.assert_frame_equal(part, want)


def test_secondary_and_robustness_rows_name_their_own_target_and_window():
    t, x = syn_tables()
    res, _ = backtest.run(syn_cfg(), t, syn_fwd(x), DAYS)
    sec = res[res["role"] == "secondary"]
    assert set(zip(sec["hypothesis"], sec["series"], sec["target"])) == {("H1", "M1-M12", "M1"),
                                                                         ("H2", "M1-M12", "M1-M12")}
    rob = res[res["role"] == "robustness"]
    assert set(rob["window"]) == {"expanding"} and set(rob["target"]) == {"M1-M6", "M5-2M6+M7"}
    p = res[(res["role"] == "primary") & (res["hypothesis"] == "H2")]
    assert set(p["window"]) == {"rolling"}


def test_shuffle_seed_k_is_the_number_in_the_id(monkeypatch):
    t, x = syn_tables()
    seen = []
    real = ev.shuffle_stats
    monkeypatch.setattr(ev, "shuffle_stats", lambda *a: seen.append(a[6]) or real(*a))
    cfg = syn_cfg(draws=10)
    cfg["backtest"]["hypotheses"] = list(reversed(cfg["backtest"]["hypotheses"]))
    backtest.run(cfg, t, syn_fwd(x), DAYS)
    assert seen == [7, 6, 5, 4, 3, 2, 1]


@pytest.mark.parametrize("hid, series", [("H5", "M3-M6 on M6-M9"), ("H2", "M1-M6")])
def test_truncate_and_recompute_event_samples(hid, series):
    t, x = syn_tables()
    f = syn_fwd(x)
    sp = spec(hid)
    full = backtest.build_sample(sp, series, sp.get("window"), t, f, H, DAYS, 2.0, 0.5)
    cut = DAYS[300]
    tc = {k: v[v["date"] <= cut] for k, v in t.items()}
    fc = f[f["date"] <= cut].copy()
    late = fc["exit_date"].map(lambda d: d is None or d > cut)
    fc.loc[late, ["fwd", "fwd_pct_m1"]] = np.nan
    part = backtest.build_sample(sp, series, sp.get("window"), tc, fc, H, DAYS[:301], 2.0, 0.5)
    want = full[full["date"].map(lambda d: DAYS.index(d) + 1 + H <= 300)].reset_index(drop=True)
    pd.testing.assert_frame_equal(part, want)


def test_h4_primary_reads_the_rolling_curvature_percentile():
    t, x = syn_tables()
    s = backtest.build_sample(spec("H4"), "M5-2M6+M7", "rolling", t, syn_fwd(x), H, DAYS, 2.0, 0.5)
    c = t["cv"].set_index("date").reindex(s["date"])
    side = lambda p: np.where(p >= 0.9, 1, np.where(p <= 0.1, -1, 0))
    assert (s["value"].to_numpy() == side(c["percentile_rolling"].to_numpy())).all()
    assert not (s["value"].to_numpy() == side(c["percentile_expanding"].to_numpy())).all()
    assert (s["position"] == -s["value"]).all()  # towards the median
    res, _ = backtest.run(syn_cfg(), t, syn_fwd(x), DAYS)
    assert set(res[(res["role"] == "primary") & (res["hypothesis"] == "H4")]["window"]) == {"rolling"}
    assert set(res[(res["role"] == "robustness") & (res["hypothesis"] == "H4")]["window"]) == {"expanding"}


# --- P4.5 costs: net as well as gross ------------------------------------------------

def test_cost_sensitivity_rows_and_their_order():
    t, x = syn_tables()
    res, prim = backtest.run(syn_cfg(), t, syn_fwd(x), DAYS)
    c = res[res["role"] == "cost sensitivity"]
    assert sorted(set(c["cost_ticks"])) == [0.5, 2.0] and len(c) == 14
    for h in prim:
        p = res[(res["role"] == "primary") & (res["part"] == "full") & (res["hypothesis"] == h)].iloc[0]
        half = c[(c["hypothesis"] == h) & (c["cost_ticks"] == 0.5)].iloc[0]["mean_net"]
        two = c[(c["hypothesis"] == h) & (c["cost_ticks"] == 2.0)].iloc[0]["mean_net"]
        assert p["cost_ticks"] == 1.0 and half > p["mean_net"] > two
        # every SYNTHETIC window has one roll inside (4 sides) and the entry price is 50 (49 held for M1)
        w = {"H1": 1, "H6": 1, "H2": 2, "H3": 2, "H7": 2, "H4": 4}.get(h)
        if w is not None:
            base = 49.0 if h in ("H1", "H6") else 50.0
            assert p["mean_gross"] - p["mean_net"] == pytest.approx(100 * 4 * w * 0.01 / base, abs=1e-9)
            assert half == pytest.approx(p["mean_gross"] - 100 * 4 * w * 0.005 / base, abs=1e-9)


def test_sides_charged_on_a_real_window_spanning_a_roll():
    """SYNTHETIC rolled data (test_forward): signal 4 Jan, 3-day M1-M3 window from 5 to 10 Jan
    spans the 6 Jan roll close: entry, exit and two sides at the roll, per leg (2 legs)."""
    from .test_forward import row, table
    f, *_ = table()
    r = row(f, date(2012, 1, 4), "M1-M3", 3)
    assert r["rolls_in_window"] == 1 and r["abs_weight"] == 2
    one = pd.DataFrame([r])
    assert backtest.costs(one, 1.0, 0.01, None).iloc[0] == pytest.approx(100 * (2 + 2) * 2 * 0.01 / r["px_m1_entry"])
    m = pd.DataFrame([row(f, date(2012, 1, 5), "M1", 3)])  # entry on the roll day: no roll inside
    assert m["rolls_in_window"].iloc[0] == 0
    assert backtest.costs(m, 1.0, 0.01, None).iloc[0] == pytest.approx(100 * 2 * 1 * 0.01 / m["px_held_entry"].iloc[0])


def test_report_section_gross_net_table_and_fee_note():
    t, x = syn_tables()
    cfg = syn_cfg()
    res, prim = backtest.run(cfg, t, syn_fwd(x), DAYS)
    text = backtest.format_section(res, prim, cfg, "x", run=_lab(cfg, prim))
    assert "exchange fee not included, unconfirmed" in text
    lines = text.splitlines()
    i = lines.index("id  gross     net 0.5 tick  net 1 tick  net 2 tick")
    c = res[res["role"] == "cost sensitivity"]
    for j, (h, r) in enumerate(prim.items(), start=1):
        got = lines[i + j].split()
        half = c[(c["hypothesis"] == h) & (c["cost_ticks"] == 0.5)]["mean_net"].iloc[0]
        two = c[(c["hypothesis"] == h) & (c["cost_ticks"] == 2.0)]["mean_net"].iloc[0]
        assert got == [h] + [format(v, "+.4f") for v in (r["mean_gross"], half, r["mean_net"], two)]


def _lab(cfg, prim, sha="SYNTHETICSHA"):
    """The run label (PLAN L3, A138) of a SYNTHETIC run. syn_cfg's [backtest] differs from the pre-registration
    (fewer shuffles, SYNTHETIC dates), so it is labelled an exploratory run, truthfully."""
    from crude_dashboard.indicators.futures import runs
    return runs.run_label(cfg, "SYNTHETIC.xlsx", sha, DAYS[-1], {h: r["verdict"] for h, r in prim.items()},
                          spec_sha256=backtest.prereg_sha256(cfg))


def test_report_and_section_stop_on_a_label_for_other_verdicts():
    """The run label must describe these results (a check on the caller, never on data)."""
    t, x = syn_tables()
    cfg = syn_cfg()
    res, prim = backtest.run(cfg, t, syn_fwd(x), DAYS)
    lab = _lab(cfg, prim)
    prim["H2"]["verdict"] = "changed after labelling"
    with pytest.raises(DataError, match="run label verdicts"):
        backtest.format_section(res, prim, cfg, "x", run=lab)
    with pytest.raises(DataError, match="run label verdicts"):
        backtest.format_report(res, prim, cfg, "x", run=lab)


def test_report_section_says_which_run():
    t, x = syn_tables()
    cfg = syn_cfg()
    res, prim = backtest.run(cfg, t, syn_fwd(x), DAYS)
    for p in prim.values():
        p.update(verdict=ev.NOT_SUPPORTED)
    lines = backtest.format_section(res, prim, cfg, "x", run=_lab(cfg, prim)).splitlines()
    assert lines[0] == "== Phase 4 backtest: the seven pre-registered hypotheses (P4.4, A95, A96) =="
    assert lines[1] == (f"Run: exploratory run, pull ending {_dd(DAYS[-1])} (specification differs from the "
                        "pre-registration; the pre-registered result is A100, pull ending 28 Oct 2026, A138).")


def test_changed_settings_can_never_say_nothing_tuned():
    """Defence in depth (A139 Q4): the backtest module has no entry point of its own and the build stops on a
    changed pre-registration SHA-256, but a direct call of the backtest code with changed settings must still be
    labelled an exploratory run: format_section and format_report refuse a label that says "nothing tuned"
    (pre-registered run or extended-sample check) for settings whose SHA-256 is not A100's, and a frozen label
    (no rerun) for any results. SYNTHETIC: syn_cfg's [backtest] is not the pre-registration."""
    from crude_dashboard.indicators.futures import runs
    t, x = syn_tables()
    cfg = syn_cfg()
    assert backtest.prereg_sha256(cfg) != cfg["prereg_run"]["prereg_sha256"]
    res, prim = backtest.run(cfg, t, syn_fwd(x), DAYS)
    v = {h: r["verdict"] for h, r in prim.items()}
    a100 = cfg["prereg_run"]["prereg_sha256"]
    forged = [runs.run_label(cfg, "SYNTHETIC.xlsx", "SYNTHETICSHA", DAYS[-1], v, spec_sha256=a100),  # extended
              runs.run_label(cfg, "SYNTHETIC.xlsx", cfg["prereg_run"]["sha256"], DAYS[-1], v, spec_sha256=a100),
              runs.frozen_label(cfg)]
    assert [f.kind for f in forged] == [runs.EXTENDED, runs.PREREG, runs.FROZEN]
    for f, msg in zip(forged, ("does not fit these settings", "does not fit these settings", "frozen label")):
        with pytest.raises(DataError, match=msg):
            backtest.format_section(res, prim, cfg, "x", run=f)
        with pytest.raises(DataError, match=msg):
            backtest.format_report(res, prim, cfg, "x", run=f)
    honest = _lab(cfg, prim)
    assert honest.kind == runs.SPEC_DIFFERS
    for text in (backtest.format_section(res, prim, cfg, "x", run=honest),
                 backtest.format_report(res, prim, cfg, "x", run=honest)):
        assert "exploratory run" in text and "nothing tuned" not in text


def test_a100_settings_refuse_an_exploratory_label():
    """The other direction: with A100's own [backtest] the label must not say the specification differs.
    SYNTHETIC results; the real [backtest] is only hashed and compared here, never run."""
    from crude_dashboard.indicators.futures import loader, runs
    t, x = syn_tables()
    scfg = syn_cfg()
    res, prim = backtest.run(scfg, t, syn_fwd(x), DAYS)
    real = loader.load_config()
    v = {h: r["verdict"] for h, r in prim.items()}
    lab = runs.run_label(real, "SYNTHETIC.xlsx", "SYNTHETICSHA", DAYS[-1], v, spec_sha256="SYNTHETIC-other")
    assert lab.kind == runs.SPEC_DIFFERS
    with pytest.raises(DataError, match="does not fit these settings"):
        backtest.format_section(res, prim, real, "x", run=lab)
    with pytest.raises(DataError, match="does not fit these settings"):
        backtest.format_report(res, prim, real, "x", run=lab)


def test_a100_settings_refuse_a_frozen_label_for_results():
    """A frozen label (A100 as recorded, no rerun, A139) never labels backtest results, even with A100's own
    settings, where the SHA-256 check alone would let it through. SYNTHETIC results, all seven not supported,
    so the frozen label's verdicts match them and only the frozen-label refusal can stop the call."""
    from crude_dashboard.indicators.futures import loader, runs
    t, x = syn_tables()
    res, prim = backtest.run(syn_cfg(), t, syn_fwd(x), DAYS)
    for p in prim.values():
        p.update(verdict=ev.NOT_SUPPORTED)
    real = loader.load_config()
    f = runs.frozen_label(real)
    assert f.verdicts == {h: r["verdict"] for h, r in prim.items()}
    assert backtest.prereg_sha256(real) == real["prereg_run"]["prereg_sha256"]
    with pytest.raises(DataError, match="frozen label"):
        backtest.format_section(res, prim, real, "x", run=f)
    with pytest.raises(DataError, match="frozen label"):
        backtest.format_report(res, prim, real, "x", run=f)


# P4.6 plain-English report (A102), on SYNTHETIC runs


def _report(beta=0.0, edit=None):
    t, x = syn_tables()
    cfg = syn_cfg()
    res, prim = backtest.run(cfg, t, syn_fwd(x, beta=beta), DAYS)
    if edit:
        edit(prim)
    return backtest.format_report(res, prim, cfg, "SYNTHETICSHA", run=_lab(cfg, prim)), res, prim, cfg


def _none(p):
    for r in p.values():
        r.update(verdict=ev.NOT_SUPPORTED)


def _body(text):
    """Report lines after the title block (title, rule, blank) and the run line (PLAN L3) with its blank."""
    return text.splitlines()[5:]


def _dd(d):
    return f"{pd.Timestamp(d):%d %b %Y}"


def test_report_leads_with_none_supported():
    text, _, prim, _ = _report(edit=_none)
    assert _body(text)[0] == "Verdict (exploratory run): none of the seven pre-registered hypotheses is supported."
    assert text.splitlines()[3].startswith(f"Run: exploratory run on the pull ending {_dd(DAYS[-1])} "
                                           "(SYNTHETIC.xlsx): its specification differs from the pre-registration")
    assert text.splitlines()[3].endswith("Every figure below is from this run.")
    assert "Opposite to prediction" not in text


def test_report_lead_names_the_supported_ones():
    text, _, prim, _ = _report(beta=1.0)  # SYNTHETIC planted effect: H1, H3, H7 (and here H6) supported
    sup = [h for h, r in prim.items() if r["verdict"] == ev.SUPPORTED]
    assert {"H1", "H3", "H7"} <= set(sup)
    assert _body(text)[0] == (f"Verdict (exploratory run): {len(sup)} of the seven pre-registered hypotheses are "
                              f"supported ({', '.join(sup)}).")
    differ = [h for h, r in prim.items() if r["verdict"] != ev.NOT_SUPPORTED]  # A100 recorded all not supported
    assert f"Its verdicts differ from those recorded in A100 for {', '.join(differ)} (" in text.splitlines()[3]
    text, _, _, _ = _report(beta=1.0, edit=lambda p: [r.update(verdict=ev.NOT_SUPPORTED) for h, r in p.items()
                                                       if h != "H3"])
    assert _body(text)[0] == "Verdict (exploratory run): 1 of the seven pre-registered hypotheses is supported (H3)."


def test_report_table_rows_come_from_the_results():
    text, res, prim, cfg = _report()
    lines = text.splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("Hypothesis") and "Threshold" in ln)
    for j, (h, r) in enumerate(prim.items(), start=1):
        unit = "log %" if h in ("H1", "H6") else "% of M1"
        want = (f"{h + ' ' + backtest._name(r['spec']):<22s}{format(r['full']['statistic'], '+.4f'):>8s}"
                f"{format(r['threshold'], '.4f'):>11s}{r['full']['n_nonoverlap']:>15d}    "
                f"{format(r['mean_net'], '+.4f'):>7s} {unit:<8s} {r['verdict']}")
        assert lines[i + j] == want
    for col in ("- Statistic:", "- Threshold:", "- Non-overlapping n:", "- Net at 1 tick:", "- Verdict:"):
        assert sum(ln.startswith(col) for ln in lines) == 1, col
    assert "(H1, H3, H7) it is the Spearman" in text and "(H2, H4, H5, H6) it is the mean" in text
    assert "log % of the held M1 price (H1, H6)" in text


def test_report_fixed_rule_figures_come_from_config():
    text, _, prim, cfg = _report(edit=_none)
    assert "at the 99.29th percentile (0.05/7 for a family of 7)" in text
    assert "at least 8 independent observations in the full sample and in each half" in text
    assert f"over {cfg['backtest']['shuffle_draws']:,} versions with the signal shuffled in blocks of 20 " \
           "consecutive signal days" in text
    counts = ", ".join(f"{h} {r['full']['n_nonoverlap']}" for h, r in prim.items())
    assert f"); {counts}. With samples" in text


def test_report_sample_lines_every_hypothesis():
    text, res, prim, cfg = _report()
    z = cfg["signals"]["rv_flag_z"]
    for h, r in prim.items():
        f = r["full"]
        ln = (f"- {h} {backtest._name(r['spec'])}: {backtest._what(r['spec'], 20, z)}. Sample {_dd(r['first_date'])} "
              f"to {_dd(r['last_date'])}, {f['n']:,} signal days")
        if r["spec"]["kind"] == "continuous":
            assert r["first_position_date"] > r["first_date"]  # SYNTHETIC: no expanding percentile for 50 days
            ln += (f"; the correlation uses the whole sample, one-lot positions from {_dd(r['first_position_date'])} "
                   f"(the first expanding percentile), {f['n_positions']:,} positions, "
                   f"{f['n_nonoverlap_positions']} of them non-overlapping")
        else:
            ln += f"; {f['n_positions']:,} event days, the first on {_dd(r['first_position_date'])}"
        ln += f"; halves split on {_dd(r['split_date'])}."
        assert ln in text.splitlines(), (h, ln)
    assert "- So for H1, H3, H7 the correlations start in 2001 but the one-lot positions start in 2001." in text


def test_report_hypothesis_sentences():
    cfg = syn_cfg()
    z = cfg["signals"]["rv_flag_z"]
    want = {
        "H1": "a higher M1-M6 spread (as % of M1) is followed by a higher rolled M1 return over the next 20 days",
        "H2": "when the M1-M6 spread's rolling percentile is 0.90 or above, the rolled spread falls over the next "
              "20 days, and when it is 0.10 or below, it rises",
        "H3": "a rise in the rolled M1-M6 spread over 20 days is followed by a further rise over the next 20 days",
        "H4": "an unusual M5-2M6+M7 butterfly (rolling percentile 0.90 or above, or 0.10 or below) moves back "
              "towards its median over the next 20 days",
        "H5": "when the M3-M6 on M6-M9 relative-value z-score is above 2, the residual falls over the next 20 days, "
              "and when it is below -2, it rises",
        "H6": "when the 20-day and 60-day rolled M1 returns are both positive (or both negative), the next 20 days' "
              "rolled M1 return has the same sign",
        "H7": "a larger 20-day rolled M1 minus M12 return (the front outperforming the back) is followed by a rise "
              "in the rolled M1-M12 spread over the next 20 days"}
    for h, w in want.items():
        assert backtest._what(spec(h), 20, z) == w, h


def test_report_stops_on_a_sign_it_has_no_wording_for():
    t, x = syn_tables()
    cfg = syn_cfg()
    res, prim = backtest.run(cfg, t, syn_fwd(x), DAYS)
    prim["H2"]["spec"] = {**prim["H2"]["spec"], "predicted_sign": 1}
    with pytest.raises(DataError, match="no plain-English wording"):
        backtest.format_report(res, prim, cfg, "x", run=_lab(cfg, prim))


def test_first_position_date_is_the_first_day_with_a_position():
    t, x = syn_tables()
    cfg = syn_cfg()
    f = syn_fwd(x)
    _, prim = backtest.run(cfg, t, f, DAYS)
    for h in ("H1", "H2", "H6"):
        sp = spec(h)
        s = backtest.build_sample(sp, sp["series"], sp.get("window"), t, f, H, DAYS, cfg["signals"]["rv_flag_z"],
                                  cfg["backtest"]["median_split"])
        assert prim[h]["first_position_date"] == s.loc[s["position"] != 0, "date"].iloc[0]


def test_report_meaning_fee_shuffle_and_dashboard_when_none_supported():
    text, _, prim, _ = _report(edit=_none)
    assert "exchange fee not included, unconfirmed" in text.lower()
    assert "not proof that no relationship exists" in text
    n = sorted((r["full"]["n_nonoverlap"], h) for h, r in prim.items())
    assert f"as few as {n[0][0]} ({n[0][1]})" in text and f"at most {n[-1][0]} ({n[-1][1]})" in text
    assert "does not change any verdict" in text
    last = [ln for ln in text.splitlines() if ln][-1]
    assert last == ('What this means for the dashboard: the futures indicator reports curve state and relative '
                    'value descriptively, and its directional assessment says "no evidence".')


def test_report_shuffle_and_dashboard_lines_follow_the_verdicts():
    text, _, _, _ = _report(beta=1.0)  # SYNTHETIC: some supported
    assert "does not change any verdict" not in text
    assert "weaker evidence" in text
    assert '"no evidence"' not in text

    def opp(p):
        _none(p)
        p["H2"].update(verdict=ev.OPPOSITE)
    text, _, _, _ = _report(edit=opp)
    assert "does not change any verdict" not in text
    assert "Opposite to prediction, not supported: H2." in _body(text)
    assert '"no evidence"' not in text
    assert [ln for ln in text.splitlines() if ln][-1] == (
        "What this means for the dashboard: no hypothesis is supported, but H2 came out opposite to prediction; "
        "Max decides in Phase 5 what the directional assessment says.")


def test_report_has_no_number_that_is_not_in_the_inputs():
    """Every number in the report text comes from the primary results or the config; ids,
    ranks, A/D/P numbers, dates and years are removed first."""
    import re
    text, res, prim, cfg = _report(edit=_none)
    allowed = set()

    def add(v):
        if isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, float, np.integer, np.floating)) or pd.isna(v):
            return
        for fmt in ("+.4f", ".4f", "g", "d", ".2f"):
            try:
                allowed.add(format(v, fmt).lstrip("+-"))
            except (ValueError, TypeError):
                pass

    def walk(o):
        if isinstance(o, dict):
            [walk(v) for v in o.values()]
        elif isinstance(o, list):
            [walk(v) for v in o]
        else:
            add(o)
    for r in prim.values():
        walk({k: r[k] for k in ("full", "threshold", "mean_net")})
        walk(r["spec"])
    walk(cfg["backtest"])
    walk(cfg["signals"])
    add(100 * (1 - cfg["backtest"]["family_alpha"] / cfg["backtest"]["family_size"]))
    clean = re.sub(r"\d{2} \w{3} \d{4}", "", text)
    clean = re.sub(r"\b(H|M|A|D|P)\d+(\.\d+)?\b|\b2M\d+\b|SHA-256", "", clean)
    # years only; no count in the report is printed as a bare 1900-2099 (counts take a comma from 1,000)
    clean = re.sub(r"\b(19|20)\d{2}\b", "", clean)
    nums = [x.lstrip("+-").replace(",", "") for x in re.findall(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?", clean)]
    assert format(prim["H1"]["full"]["statistic"], "+.4f").lstrip("+-") in nums  # decimals survive extraction
    assert format(prim["H1"]["threshold"], ".4f") in nums
    bad = [x for x in nums if x not in allowed]
    assert not bad, bad
