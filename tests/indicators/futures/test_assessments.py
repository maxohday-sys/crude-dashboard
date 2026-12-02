"""Phase 5 assessments (A103) on SYNTHETIC tables built by hand (made-up dates, changes
and percentiles). No market data."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import assessments as asm, loader

D = [date(2001, 1, 1) + timedelta(i) for i in range(8)]


def syn_mom():
    """SYNTHETIC spread momentum: M1-M6 at 20 days, plus rows that must be ignored."""
    pct = [np.nan, 0.05, 0.10, 0.1000001, 0.5, 0.8999999, 0.90, 0.97]
    rows = []
    for i, d in enumerate(D):
        rows.append({"date": d, "pair": "M1-M6", "horizon_days": 20, "base_date": d - timedelta(28),
                     "chg_usd_bbl": 0.1 * i, "px_m1_base": 50.0, "chg_pct_m1": 0.2 * i,
                     "percentile_expanding": 0.99, "percentile_rolling": pct[i],
                     "price_available_from": d + timedelta(1)})
        rows.append({**rows[-1], "horizon_days": 5, "percentile_rolling": 0.0})
        rows.append({**rows[-2], "pair": "M1-M12", "percentile_rolling": 1.0})
    return pd.DataFrame(rows).sample(frac=1, random_state=0)  # SYNTHETIC rows out of date order


def test_curve_state_readings_and_inclusive_bounds():
    c = asm.curve_state(syn_mom(), (1, 6), 20, "rolling", 0.10, 0.90)
    assert list(c.columns) == asm.CURVE_COLUMNS
    assert c["date"].tolist() == D
    assert c["reading"].tolist() == [None, asm.LOOSENING, asm.LOOSENING, asm.NEUTRAL, asm.NEUTRAL, asm.NEUTRAL,
                                     asm.TIGHTENING, asm.TIGHTENING]
    assert c["status"].tolist() == ["data missing"] + ["ok"] * 7
    assert c["percentile"].iloc[7] == 0.97 and c["chg_pct_m1"].iloc[7] == pytest.approx(1.4)
    assert c["chg_usd_bbl"].iloc[7] == pytest.approx(0.7) and c["base_date"].iloc[7] == D[7] - timedelta(28)
    assert (c["pair"] == "M1-M6").all() and (c["horizon_days"] == 20).all() and (c["window"] == "rolling").all()
    assert c["price_available_from"].tolist() == [d + timedelta(1) for d in D]


def test_curve_state_uses_the_named_window():
    c = asm.curve_state(syn_mom(), (1, 6), 20, "expanding", 0.10, 0.90)
    assert (c["reading"] == asm.TIGHTENING).all()


def test_curve_state_blank_change_is_data_missing():
    m = syn_mom()
    m.loc[(m["pair"] == "M1-M6") & (m["horizon_days"] == 20) & (m["date"] == D[4]), "chg_pct_m1"] = np.nan
    c = asm.curve_state(m, (1, 6), 20, "rolling", 0.10, 0.90)
    assert c["reading"].iloc[4] is None and c["status"].iloc[4] == "data missing"


@pytest.mark.parametrize("pair,h", [((1, 3), 20), ((1, 6), 60)])
def test_curve_state_missing_series_stops(pair, h):
    with pytest.raises(DataError, match="curve state"):
        asm.curve_state(syn_mom(), pair, h, "rolling", 0.10, 0.90)


def test_curve_state_duplicate_day_stops():
    m = syn_mom()
    with pytest.raises(DataError, match="more than one row"):
        asm.curve_state(pd.concat([m, m[(m["pair"] == "M1-M6") & (m["horizon_days"] == 20)].iloc[[0]]]),
                        (1, 6), 20, "rolling", 0.10, 0.90)


def test_curve_state_bad_bounds_or_window_stop():
    with pytest.raises(DataError, match="low"):
        asm.curve_state(syn_mom(), (1, 6), 20, "rolling", 0.90, 0.10)
    with pytest.raises(DataError, match="window"):
        asm.curve_state(syn_mom(), (1, 6), 20, "weekly", 0.10, 0.90)


def test_curve_state_truncate_and_recompute():
    m = syn_mom()
    full = asm.curve_state(m, (1, 6), 20, "rolling", 0.10, 0.90)
    part = asm.curve_state(m[m["date"] <= D[5]], (1, 6), 20, "rolling", 0.10, 0.90)
    pd.testing.assert_frame_equal(part, full.iloc[:6])


def test_config_curve_state_uses_the_existing_flag_levels():
    """E2: no new threshold; the curve state levels equal the headline flag levels."""
    cfg = loader.load_config()
    a = cfg["assessments"]
    assert (a["curve_low"], a["curve_high"]) == (cfg["headline"]["flag_low"], cfg["headline"]["flag_high"])
    assert a["curve_pair"] == [1, 6] and a["curve_horizon"] == 20 and a["curve_window"] == "rolling"


# P5.2 relative-value dislocations: liquidity and stale flags (E3, E4, E5), SYNTHETIC

DAYS = [date(2002, 1, 1) + timedelta(i) for i in range(4)]


def syn_daily():
    """SYNTHETIC per-contract rows: AA liquid; BB thin volume (900); CC open interest 50,000
    on day 0 then 9,000; DD blank volume on day 3; EE unchanged on day 2; FF unchanged on
    day 1; GG exactly 2,000 lots volume and 20,000 open interest; HH 1,500 lots volume with
    ample open interest (thin only at double the volume minimum)."""
    rows = []
    for i, d in enumerate(DAYS):
        for t, vol, oi, unch in (("AA", 5000, 50000, False), ("BB", 900, 50000, False),
                                 ("CC", 5000, 50000 if i < 1 else 9000, False),
                                 ("DD", 5000 if i != 3 else np.nan, 50000, False),
                                 ("EE", 5000, 50000, i == 2), ("FF", 5000, 50000, i == 1),
                                 ("GG", 2000, 20000, False), ("HH", 1500, 50000, False)):
            rows.append({"date": d, "ticker": t, "px_volume": vol, "open_int": oi, "px_unchanged": unch})
    return pd.DataFrame(rows)


def syn_rv():
    rows = []
    for i, d in enumerate(DAYS):
        rows.append({"date": d, "pair": "P-mid", "zscore": 2.5, "dashboard_flag": "residual high",
                     "ticker_near": "AA", "ticker_mid": "AA", "ticker_far": "CC",
                     "known_issue": "SYNTHETIC issue" if i == 1 else np.nan, "price_available_from": d})
        rows.append({"date": d, "pair": "P-front", "zscore": 3.0, "dashboard_flag": None,
                     "ticker_near": "BB", "ticker_mid": "BB", "ticker_far": "BB", "known_issue": np.nan,
                     "price_available_from": d})
    return pd.DataFrame(rows)


def syn_cv():
    legs = {("F1", 0): ("AA", "EE", "BB"), ("F1", 2): ("AA", "EE", "AA"), ("F1", 3): ("AA", "DD", "AA"),
            ("F2", 1): ("FF", "GG", "AA"), ("F3", 2): ("AA", "GG", "EE"), ("F4", 2): ("AA", "HH", "AA")}
    rows = []
    for i, d in enumerate(DAYS):
        for f in ("F1", "F2", "F3", "F4"):
            a, b, c = legs.get((f, i), ("AA", "AA", "AA"))
            rows.append({"date": d, "butterfly": f, "percentile_rolling": 0.95, "percentile_expanding": 0.5,
                         "dashboard_flag": "unusual: high" if (f, i) in legs else None,
                         "ticker_a": a, "ticker_b": b, "ticker_c": c, "known_issue": np.nan,
                         "price_available_from": d})
    return pd.DataFrame(rows)


def _dis(vol=1000, oi=10000, window="rolling"):
    return asm.dislocations(syn_rv(), syn_cv(), syn_daily(), DAYS, vol, oi, window)


def test_dislocations_only_flagged_items_date_major():
    d = _dis()
    assert list(d.columns) == asm.DIS_COLUMNS
    assert list(zip(d["date"], d["item"])) == [
        (DAYS[0], "P-mid"), (DAYS[0], "F1"), (DAYS[1], "P-mid"), (DAYS[1], "F2"),
        (DAYS[2], "P-mid"), (DAYS[2], "F1"), (DAYS[2], "F3"), (DAYS[2], "F4"), (DAYS[3], "P-mid"), (DAYS[3], "F1")]
    assert set(d.loc[d["item"] == "P-mid", "kind"]) == {"relative value"}
    assert set(d.loc[d["item"] != "P-mid", "kind"]) == {"butterfly"}
    assert (d.loc[d["item"] == "P-mid", "measure"] == "zscore").all() and d["value"].iloc[0] == 2.5
    assert (d.loc[d["item"] != "P-mid", "measure"] == "percentile_rolling").all() and d["value"].iloc[1] == 0.95
    assert d["side"].iloc[1] == "unusual: high" and d["tickers"].iloc[0] == "AA/AA/CC"
    e = _dis(window="expanding")
    assert (e.loc[e["item"] == "F1", "measure"] == "percentile_expanding").all() and e["value"].iloc[1] == 0.5


def test_each_legs_values_in_its_own_columns():
    r = _dis().set_index(["date", "item"]).loc[(DAYS[2], "P-mid")]
    assert [r[f"ticker_{k}"] for k in (1, 2, 3)] == ["AA", "AA", "CC"]
    assert [r[f"volume_{k}"] for k in (1, 2, 3)] == [5000, 5000, 5000]
    assert [r[f"oi_{k}"] for k in (1, 2, 3)] == [50000, 50000, 9000]  # day 1's open interest
    assert [r[f"unchanged_{k}"] for k in (1, 2, 3)] == [False, False, False]
    r = _dis().set_index(["date", "item"]).loc[(DAYS[3], "F1")]
    assert pd.isna(r["volume_2"]) and r["ticker_2"] == "DD"


def test_open_interest_is_the_previous_ice_day_and_first_day_fails_as_data_missing():
    d = _dis().set_index(["date", "item"])
    r = d.loc[(DAYS[0], "P-mid")]  # no earlier ICE day, so no open interest is public yet
    assert r["liquidity"] == asm.FAILS and r["leg_data_missing"] and pd.isna(r["oi_date"])
    assert r["liquidity_reason"].count("data missing: no open interest public yet on AA") == 1  # named once
    assert "on CC" in r["liquidity_reason"]
    r = d.loc[(DAYS[1], "P-mid")]  # day 0's open interest (CC 50,000), although CC's own day-1 value is 9,000
    assert r["liquidity"] == asm.PASS and r["oi_date"] == DAYS[0] and r["oi_min"] == 50000
    assert r["liquidity_reason"] is None and r["known_issue"] == "SYNTHETIC issue"
    r = d.loc[(DAYS[2], "P-mid")]  # day 1's (CC 9,000)
    assert r["liquidity"] == asm.FAILS and r["liquidity_reason"] == "open interest 9,000 on CC"
    assert pd.isna(d.loc[(DAYS[2], "P-mid"), "known_issue"])


def test_volume_blank_volume_and_stale_on_each_leg_position():
    d = _dis().set_index(["date", "item"])
    r = d.loc[(DAYS[0], "F1")]
    assert r["liquidity"] == asm.FAILS and "volume 900 on BB" in r["liquidity_reason"] and r["volume_min"] == 900
    r = d.loc[(DAYS[3], "F1")]
    assert r["liquidity"] == asm.FAILS and r["liquidity_reason"] == "data missing: volume blank on DD"
    assert r["volume_min"] == 5000 and r["leg_data_missing"] and not r["possibly_stale"]
    for day, item, tick, flags in ((DAYS[1], "F2", "FF", [True, False, False]),   # first leg
                                   (DAYS[2], "F1", "EE", [False, True, False]),   # middle leg
                                   (DAYS[2], "F3", "EE", [False, False, True])):  # last leg
        r = d.loc[(day, item)]
        assert r["possibly_stale"] and r["unchanged_tickers"] == tick and r["liquidity"] == asm.PASS, (item, tick)
        assert [r[f"unchanged_{k}"] for k in (1, 2, 3)] == flags, item
    assert not d.loc[(DAYS[1], "P-mid"), "possibly_stale"]


def test_thresholds_are_inclusive_minimums():
    d = _dis(5000, 50000).set_index(["date", "item"])
    assert d.loc[(DAYS[1], "P-mid"), "liquidity"] == asm.PASS  # exactly 5,000 and 50,000
    assert _dis(5001, 50000).set_index(["date", "item"]).loc[(DAYS[1], "P-mid"), "liquidity"] == asm.FAILS
    assert _dis(5000, 50001).set_index(["date", "item"]).loc[(DAYS[1], "P-mid"), "liquidity"] == asm.FAILS


def test_fail_counts_at_scaled_minimums_use_the_same_rule():
    d = _dis()
    c = asm.fail_counts(d, 1000, 10000, [0.5, 1.0, 2.0])
    assert c[1.0] == {"P-mid": (3, 4, 1), "F1": (2, 3, 2), "F2": (0, 1, 0), "F3": (0, 1, 0), "F4": (0, 1, 0)}
    assert c[0.5] == {"P-mid": (1, 4, 1), "F1": (2, 3, 2), "F2": (0, 1, 0), "F3": (0, 1, 0), "F4": (0, 1, 0)}
    # at double: GG exactly at 2,000 / 20,000 passes; HH's 1,500 lots fails on volume alone
    assert c[2.0] == {"P-mid": (3, 4, 1), "F1": (2, 3, 2), "F2": (0, 1, 0), "F3": (0, 1, 0), "F4": (1, 1, 0)}
    for k in (0.5, 1.0, 2.0):  # equal to dislocations run at the scaled minimums
        dk = _dis(1000 * k, 10000 * k)
        for item, (f, n, m) in c[k].items():
            g = dk[dk["item"] == item]
            assert (f, n) == ((g["liquidity"] == asm.FAILS).sum(), len(g)), (k, item)


def test_dislocation_stops():
    with pytest.raises(DataError, match="no daily row"):
        asm.dislocations(syn_rv(), syn_cv(), syn_daily()[lambda x: x["ticker"] != "CC"], DAYS, 1000, 10000, "rolling")
    with pytest.raises(DataError, match="not an ICE trading day"):
        asm.dislocations(syn_rv(), syn_cv(), syn_daily(), DAYS[1:], 1000, 10000, "rolling")
    with pytest.raises(DataError, match="more than one daily row"):
        asm.dislocations(syn_rv(), syn_cv(), pd.concat([syn_daily(), syn_daily().iloc[[0]]]), DAYS, 1000, 10000,
                         "rolling")
    with pytest.raises(DataError, match="window"):
        _dis(window="weekly")


def test_dislocations_truncate_and_recompute():
    full = _dis()
    cut = DAYS[2]
    part = asm.dislocations(syn_rv()[lambda x: x["date"] <= cut], syn_cv()[lambda x: x["date"] <= cut],
                            syn_daily()[lambda x: x["date"] <= cut], DAYS[:3], 1000, 10000, "rolling")
    pd.testing.assert_frame_equal(part, full[full["date"] <= cut].reset_index(drop=True))


def test_config_liquidity_values():
    a = loader.load_config()["assessments"]
    assert (a["min_leg_volume"], a["min_leg_oi"], a["liquidity_sensitivity"]) == (1000, 10000, [0.5, 2.0])


# P5.3 directional reading (E7), SYNTHETIC verdicts

from crude_dashboard.indicators.futures import evaluation as ev  # noqa: E402


def _verdicts(**over):
    v = {f"H{i}": ev.NOT_SUPPORTED for i in range(1, 8)}
    v.update(over)
    return v


IDS = [f"H{i}" for i in range(1, 8)]
DD = [date(2002, 1, 3), date(2002, 1, 4)]
AV = [date(2002, 1, 4), date(2002, 1, 7)]


def _cfg(record=None):
    """The real config; with record, a SYNTHETIC [prereg_run] verdict record in place of A100's."""
    from crude_dashboard.indicators.futures import loader
    cfg = loader.load_config()
    if record is not None:
        cfg["prereg_run"] = {**cfg["prereg_run"], "verdicts": dict(record)}
    return cfg


def _run(v, sha="SYNTHETICSHA"):
    """The run label (PLAN L3, A138) of a SYNTHETIC rerun with verdicts v; the recorded A100 run is the real
    config's (all seven not supported)."""
    from crude_dashboard.indicators.futures import backtest, runs
    cfg = _cfg()
    return runs.run_label(cfg, "SYNTHETIC.xlsx", sha, date(2002, 1, 4), v, spec_sha256=backtest.prereg_sha256(cfg))


def _frozen(record):
    """The label of an ordinary build (A139): no rerun, the verdicts recorded in [prereg_run] (SYNTHETIC record)."""
    from crude_dashboard.indicators.futures import runs
    return runs.frozen_label(_cfg(record))


def _dir(v, ids=IDS, dd=DD, av=AV):
    """An ordinary build's directional rows when [prereg_run] records v (SYNTHETIC record)."""
    return asm.directional(v, ids, dd, av, run=_frozen(v))


def _dir_check(check, sha="SYNTHETICSHA"):
    """A --rerun-backtest build's directional rows: A100's recorded verdicts, the rerun's label beside them."""
    return asm.directional(_verdicts(), IDS, DD, AV, run=_run(check, sha))


FROZEN_NOTE = ("no futures signal passed the pre-registered Phase 4 backtest (A100, pull ending 28 Oct 2026); not "
               "rerun on this build, verdicts as recorded in config.toml (A139); bullish, neutral and bearish are not "
               "shown")


def test_directional_no_evidence_every_day():
    d = _dir(_verdicts(H5=ev.INSUFFICIENT))
    assert list(d.columns) == asm.DIRECTIONAL_COLUMNS
    assert d["date"].tolist() == DD and d["available_from"].tolist() == AV
    assert (d["reading"] == "no evidence").all() and (d["status"] == "ok").all()
    assert (d["note"] == FROZEN_NOTE).all()
    assert d["verdicts"].iloc[0] == ("H1 not supported; H2 not supported; H3 not supported; H4 not supported; "
                                     "H5 insufficient evidence; H6 not supported; H7 not supported")


def test_directional_opposite_is_not_validated():
    d = _dir(_verdicts(H3=ev.OPPOSITE))
    assert (d["reading"] == "no evidence").all() and "H3 opposite to prediction, not supported" in d["verdicts"].iloc[0]


def test_directional_stops_on_a_supported_recorded_verdict():
    """A106 applies to the frozen A100 verdicts: a recorded "supported" needs Max's directional rule first."""
    with pytest.raises(DataError, match=r"H3 supported; the directional rule needs Max's design"):
        _dir(_verdicts(H3=ev.SUPPORTED))


def test_directional_stops_on_bad_verdicts():
    for v in ({"H1": ev.NOT_SUPPORTED}, _verdicts(H8=ev.NOT_SUPPORTED),
              {**{h: ev.NOT_SUPPORTED for h in IDS[:6]}, "H9": ev.NOT_SUPPORTED},
              dict(reversed(list(_verdicts().items())))):  # same ids, wrong order
        with pytest.raises(DataError, match="expected"):
            _dir(v)
    with pytest.raises(DataError, match="unknown verdict"):
        _dir(_verdicts(H2="maybe"))
    with pytest.raises(DataError, match="length"):
        _dir(_verdicts(), av=AV[:1])


def test_directional_takes_a100s_verdicts_not_the_reruns():
    """Q3 (A139): on a --rerun-backtest build a differing or supported rerun verdict never reaches the reading or
    the items (A100's frozen verdicts do) and does not stop the build; the note labels it exploratory."""
    for check in (_verdicts(H5=ev.INSUFFICIENT), _verdicts(H3=ev.SUPPORTED)):
        d = _dir_check(check)
        assert (d["reading"] == "no evidence").all()
        assert d["verdicts"].iloc[0] == "; ".join(f"H{i} not supported" for i in range(1, 8))
        assert "exploratory, for Max to decide (A138)" in d["note"].iloc[0]


def test_directional_note_names_the_run():
    """PLAN L3 (A138): the note says which run the verdicts come from; A139: an ordinary build names A100 only."""
    tail = "; bullish, neutral and bearish are not shown"
    base = "no futures signal passed the pre-registered Phase 4 backtest (A100, pull ending 28 Oct 2026)"
    from .test_compare_pulls import OLD_SHA256
    assert (_dir(_verdicts())["note"] == FROZEN_NOTE).all()
    assert (_dir_check(_verdicts(), sha=OLD_SHA256)["note"] == base + tail).all()
    assert (_dir_check(_verdicts())["note"] == base + "; the extended-sample check on the pull ending 04 Jan 2002 "
            "(same specification, nothing tuned, not new confirmation, A138) gives the same verdicts" + tail).all()
    assert (_dir_check(_verdicts(H5=ev.INSUFFICIENT), sha=OLD_SHA256)["note"] == base + "; this build of the A100 "
            "pull gives a different verdict for H5 (insufficient evidence), exploratory, for Max to decide (A138)"
            + tail).all()
    assert (_dir_check(_verdicts(H5=ev.INSUFFICIENT))["note"] == base + "; the extended-sample check on the pull "
            "ending 04 Jan 2002 gives a different verdict for H5 (insufficient evidence), exploratory, for Max to "
            "decide (A138)" + tail).all()


def test_directional_note_other_ids_and_other_specification():
    """PLAN L3: a run testing other hypotheses, or with another specification, is named so (labels only; a build
    stops first on another specification, A139 Q4, so this is defence in depth)."""
    from crude_dashboard.indicators.futures import runs
    cfg = _cfg()
    six = {h: ev.NOT_SUPPORTED for h in IDS[:6]}
    note = asm.directional_note(runs.run_label(cfg, "S.xlsx", "x", date(2002, 1, 4), six, spec_sha256=_spec()))
    assert note == ("no futures signal passed the pre-registered Phase 4 backtest (A100, pull ending 28 Oct 2026); "
                    "the extended-sample check on the pull ending 04 Jan 2002 tests H1, H2, H3, H4, H5, H6, not A100's "
                    "H1, H2, H3, H4, H5, H6, H7, exploratory, for Max to decide (A138); bullish, neutral and bearish "
                    "are not shown")
    other = runs.run_label(cfg, "S.xlsx", "x", date(2002, 1, 4), _verdicts(), spec_sha256="other")
    assert asm.directional_note(other) == (
        "no futures signal passed the pre-registered Phase 4 backtest (A100, pull ending 28 Oct 2026); the exploratory "
        "run on the pull ending 04 Jan 2002 has a specification that differs from the pre-registration, so its "
        "verdicts are not evidence either way, exploratory, for Max to decide (A138); bullish, neutral and bearish "
        "are not shown")


def test_directional_and_notes_stop_unless_given_a100s_recorded_verdicts():
    """A139: the verdicts handed to the assessments must be the label's recorded A100 verdicts (a check on the
    caller, never on data), on an ordinary build and on a --rerun-backtest build alike."""
    cfg = _cfg()
    for run in (_frozen(_verdicts()), _run(_verdicts(H2=ev.INSUFFICIENT))):
        with pytest.raises(DataError, match="not A100's recorded verdicts"):
            asm.directional(_verdicts(H2=ev.INSUFFICIENT), IDS, DD, AV, run=run)
        with pytest.raises(DataError, match="not A100's recorded verdicts"):
            asm.notes(cfg["backtest"], _verdicts(H2=ev.INSUFFICIENT), cfg["assessments"], run=run)


def _spec():
    from crude_dashboard.indicators.futures import backtest, loader
    return backtest.prereg_sha256(loader.load_config())

