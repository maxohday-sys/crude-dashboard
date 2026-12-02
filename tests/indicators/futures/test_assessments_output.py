"""P5.4 assessments output and report (A103, A107) on SYNTHETIC tables built by hand. No
market data."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import assessments as asm, evaluation as ev

D = [date(2003, 1, 1) + timedelta(i) for i in range(3)]
AV = [d + timedelta(1) for d in D]


def syn_curve():
    return pd.DataFrame({"date": D, "reading": [None, asm.NEUTRAL, asm.TIGHTENING], "pair": "M1-M6",
                         "horizon_days": 20, "base_date": [d - timedelta(28) for d in D],
                         "chg_usd_bbl": [np.nan, 0.5, 5.6], "chg_pct_m1": [np.nan, 0.6, 6.123456],
                         "window": "rolling", "percentile": [np.nan, 0.5, 0.947368],
                         "status": ["data missing", "ok", "ok"], "price_available_from": AV})[asm.CURVE_COLUMNS]


def syn_rv():
    """SYNTHETIC: the middle pair has a z from day 1; the front pair is excluded."""
    rows = []
    for i, d in enumerate(D):
        rows.append({"date": d, "pair": "P-mid", "zscore": np.nan if i == 0 else 0.5})
        rows.append({"date": d, "pair": "P-front", "zscore": np.nan})
    return pd.DataFrame(rows)


def syn_cv():
    return pd.DataFrame([{"date": d, "butterfly": "F1", "percentile_rolling": 0.95 if i == 2 else 0.5,
                          "percentile_expanding": 0.5} for i, d in enumerate(D)])


def syn_dis():
    row = dict.fromkeys(asm.DIS_COLUMNS)
    row.update(date=D[2], item="F1", kind="butterfly", side="unusual: high", measure="percentile_rolling",
               value=0.95, tickers="AA/BB/CC", volume_min=7215.0, oi_min=41987.0, oi_date=D[1],
               liquidity=asm.PASS, liquidity_reason=None, leg_data_missing=False, possibly_stale=True,
               unchanged_tickers="BB", price_available_from=AV[2],
               ticker_1="AA", ticker_2="BB", ticker_3="CC", volume_1=9000.0, volume_2=7215.0, volume_3=8000.0,
               oi_1=60000.0, oi_2=50000.0, oi_3=41987.0, unchanged_1=False, unchanged_2=True, unchanged_3=False)
    return pd.DataFrame([row], columns=asm.DIS_COLUMNS)


def syn_run(**v):
    """The run label (PLAN L3, A138) of a SYNTHETIC extended-sample check ending D[-1]."""
    from crude_dashboard.indicators.futures import backtest, loader, runs
    cfg = loader.load_config()
    return runs.run_label(cfg, "SYNTHETIC.xlsx", "SYNTHETICSHA", D[-1],
                          {**{f"H{i}": ev.NOT_SUPPORTED for i in range(1, 8)}, **v}, spec_sha256=backtest.prereg_sha256(cfg))


def syn_dir():
    return asm.directional({f"H{i}": ev.NOT_SUPPORTED for i in range(1, 8)}, [f"H{i}" for i in range(1, 8)], D, AV,
                           run=syn_run())


NOTES = {"curve state": "SYNTHETIC curve note", "relative value": "SYNTHETIC rv note"}


def _summary():
    return asm.summary(syn_curve(), syn_dis(), syn_dir(), syn_rv(), syn_cv(), ["P-front"], "rolling", NOTES)


def test_summary_rows_date_major_three_assessments_a_day():
    s = _summary()
    assert list(s.columns) == asm.ASSESS_COLUMNS
    assert list(zip(s["date"], s["assessment"])) == [(d, a) for d in D for a in asm.ASSESSMENTS]
    assert s["available_from"].tolist() == [a for a in AV for _ in range(3)]


def test_summary_curve_rows():
    c = _summary()[lambda x: x["assessment"] == "curve state"].reset_index(drop=True)
    assert c["reading"].tolist() == [None, "neutral", "tightening"]
    assert c["status"].tolist() == ["data missing", "ok", "ok"]
    assert c["value"].iloc[2] == 6.123456 and c["percentile"].iloc[2] == 0.947368
    assert c["items"].iloc[2] == "M1-M6, 20-day change +5.60 $/bbl since " + f"{D[2] - timedelta(28)}"
    assert (c["note"] == "SYNTHETIC curve note").all()


def test_summary_relative_value_rows():
    r = _summary()[lambda x: x["assessment"] == "relative value"].reset_index(drop=True)
    # day 0: the middle pair has no z yet, so "none" cannot be said; day 1: every measure defined, none flagged
    assert r["reading"].tolist() == [None, "none", "dislocations"]
    assert r["status"].tolist() == ["data missing", "ok", "ok"]
    assert pd.isna(r["value"].iloc[0]) and r["value"].tolist()[1:] == [0, 1]  # blank stays blank, never 0
    assert r["percentile"].isna().all()
    assert r["items"].iloc[2] == "F1 unusual: high (pass, possibly stale)"
    assert (r["note"] == "SYNTHETIC rv note").all()


def test_summary_directional_rows():
    d = _summary()[lambda x: x["assessment"] == "directional"].reset_index(drop=True)
    assert (d["reading"] == "no evidence").all() and (d["status"] == "ok").all()
    assert d["note"].iloc[0] == asm.directional_note(syn_run())
    assert d["items"].iloc[0].startswith("H1 not supported; ")


def test_summary_stops_when_days_differ():
    with pytest.raises(DataError, match="days"):
        asm.summary(syn_curve(), syn_dis(), syn_dir().iloc[:2], syn_rv(), syn_cv(), ["P-front"], "rolling", NOTES)
    bad = syn_dis()
    bad.loc[0, "date"] = date(2003, 2, 1)
    with pytest.raises(DataError, match="days"):
        asm.summary(syn_curve(), bad, syn_dir(), syn_rv(), syn_cv(), ["P-front"], "rolling", NOTES)


def test_summary_truncate_and_recompute():
    full = _summary()
    part = asm.summary(syn_curve().iloc[:2], syn_dis().iloc[:0], syn_dir().iloc[:2], syn_rv()[lambda x: x["date"] <= D[1]],
                       syn_cv()[lambda x: x["date"] <= D[1]], ["P-front"], "rolling", NOTES)
    pd.testing.assert_frame_equal(part, full[full["date"] <= D[1]].reset_index(drop=True))


ACFG = {"curve_horizon": 20, "curve_low": 0.10, "curve_high": 0.90, "min_leg_volume": 1000, "min_leg_oi": 10000,
        "liquidity_sensitivity": [0.5, 2.0]}
HL = {"as_of_date": D[2], "value": 14.21, "percentile": 0.944444, "flag": "high"}  # SYNTHETIC


def _report(dis=None, hl=HL):
    dis = syn_dis() if dis is None else dis
    counts = asm.fail_counts(dis, 1000, 10000, [0.5, 1.0, 2.0])
    return asm.format_report(syn_curve(), dis, syn_dir(), counts, ACFG, hl, NOTES, rv_latest="dislocations")


def test_report_leads_with_the_three_readings_on_the_latest_day():
    L = _report().splitlines()
    assert L[3] == f"Readings on {D[2]:%d %b %Y} (usable from {AV[2]:%d %b %Y}):"
    assert L[4] == (f"- Curve state: TIGHTENING. Over 20 ICE trading days since {D[2] - timedelta(28):%d %b %Y}, the "
                    "rolled M1-M6 spread changed +5.60 $/bbl (+6.12% of the M1 price); that change is at the 0.9474 "
                    "rolling percentile (tightening at 0.90 or above, loosening at 0.10 or below).")
    assert L[5] == (f"- Relative value: 1 dislocation: F1 unusual: high (rolling percentile 0.9500); pass (lowest leg "
                    f"volume 7,215 lots, lowest open interest 41,987 lots on {D[1]:%d %b %Y}); possibly stale "
                    "(unchanged settlement on BB).")
    assert L[6] == ("- Directional: NO EVIDENCE. No futures signal passed the pre-registered Phase 4 backtest (A100, "
                    "pull ending 28 Oct 2026); the extended-sample check on the pull ending 03 Jan 2003 (same "
                    "specification, nothing tuned, not new confirmation, A138) gives the same verdicts; bullish, "
                    "neutral and bearish are not shown.")


def test_report_says_curve_state_and_headline_share_the_spread():
    t = _report()
    assert ("The curve state and the headline both derive from the M1-M6 spread, so they should not be counted as "
            f"two independent signals (headline on {D[2]:%d %b %Y}: M1-M6 14.21 $/bbl, rolling percentile 0.9444, "
            "flag high).") in t.splitlines()
    t = _report(hl=None)
    assert ("The curve state and the headline both derive from the M1-M6 spread, so they should not be counted as "
            "two independent signals (headline disabled).") in t.splitlines()


def test_report_no_dislocation_and_data_missing_lines():
    L = _report(dis=syn_dis().iloc[:0]).splitlines()
    assert L[5] == "- Relative value: no dislocation."


def test_report_history_and_sensitivity():
    t = _report()
    assert ("- Curve state days: tightening 1, neutral 1, loosening 0, data missing 1 "
            f"(first reading {D[1]:%d %b %Y}).") in t.splitlines()
    assert f"{'item':<18s}{'days':>5s}{'fail (missing data)':>21s}{'half':>9s}{'double':>9s}{'stale':>9s}" in t
    assert f"{'F1':<18s}{1:>5d}{'0 (0)':>21s}{0:>9d}{0:>9d}{1:>9d}" in t.splitlines()
    assert ("- Liquidity minimums: 1,000 lots of volume and 10,000 lots of open interest per leg. Not sourced: "
            "Claude's proposals from the data and the contract size, accepted by Max (A103). Half (500 / 5,000) and "
            "double (2,000 / 20,000) are sensitivity only, never used to choose.") in t.splitlines()
    assert "SYNTHETIC curve note" in t and "SYNTHETIC rv note" in t


def test_report_relative_value_data_missing_line():
    counts = asm.fail_counts(syn_dis().iloc[:0], 1000, 10000, [0.5, 1.0, 2.0])
    t = asm.format_report(syn_curve(), syn_dis().iloc[:0], syn_dir(), counts, ACFG, HL, NOTES, rv_latest=None)
    assert t.splitlines()[5] == "- Relative value: data missing (not every item has its measure on this day)."


def test_dislocations_take_nullable_counts():
    """The build's daily table holds volume and open interest as nullable Int64 (pd.NA)."""
    daily = pd.DataFrame({"date": [D[0], D[1]] * 3, "ticker": ["AA", "AA", "BB", "BB", "CC", "CC"],
                          "px_volume": pd.array([5000, 5000, 5000, pd.NA, 5000, 5000], dtype="Int64"),
                          "open_int": pd.array([50000, 50000, 50000, 50000, pd.NA, 50000], dtype="Int64"),
                          "px_unchanged": False})
    cv = pd.DataFrame({"date": [D[1]], "butterfly": ["F1"], "percentile_rolling": [0.95],
                       "dashboard_flag": ["unusual: high"], "ticker_a": ["AA"], "ticker_b": ["BB"],
                       "ticker_c": ["CC"], "known_issue": [np.nan], "price_available_from": [AV[1]]})
    rv = pd.DataFrame(columns=["date", "pair", "zscore", "dashboard_flag", "ticker_near", "ticker_mid", "ticker_far",
                               "known_issue", "price_available_from"])
    d = asm.dislocations(rv, cv, daily, D[:2], 1000, 10000, "rolling")
    r = d.iloc[0]
    assert d["volume_2"].dtype == "float64" and d["oi_3"].dtype == "float64"
    assert pd.isna(r["volume_2"]) and pd.isna(r["oi_3"]) and r["volume_1"] == 5000.0
    assert r["liquidity"] == asm.FAILS
    assert r["liquidity_reason"] == "data missing: volume blank on BB; data missing: no open interest public yet on CC"


RV_TAIL = ("; every leg needs 1,000 lots of volume and 10,000 lots of open interest as public at the time, a blank "
           "or not-yet-public value fails as data missing, and no item is dropped (A103, A105)")
RV_HEAD = "flagged spreads and butterflies, called dislocations, not opportunities. "
A100_DEF = "A100 = the pre-registered Phase 4 run (pull ending 28 Oct 2026"


def test_notes_name_the_phase4_tests():
    """A --rerun-backtest build (SYNTHETIC extended-sample check ending 03 Jan 2003). The curve-state note keeps
    its wording (PLAN L3, A138); the relative-value note defines the two runs once and uses short tags after
    that (G2, A139)."""
    from crude_dashboard.indicators.futures import loader
    cfg = loader.load_config()
    v = {f"H{i}": ev.NOT_SUPPORTED for i in range(1, 8)}
    n = asm.notes(cfg["backtest"], v, cfg["assessments"], run=syn_run())
    assert n["curve state"] == ("a state reading of the last 20 ICE trading days, descriptive and not a forecast "
                                "(the Phase 4 test of spread momentum, H3: not supported in A100, the pre-registered "
                                "run, and in the extended-sample check on the pull ending 03 Jan 2003)")
    assert n["relative value"] == (
        RV_HEAD + "Runs: " + A100_DEF + "); check = the extended-sample check (pull ending 03 Jan 2003; same "
        "specification, nothing tuned, not new confirmation, A138). The Phase 4 tests covered only M5-2M6+M7 (H4: "
        "not supported in A100 and in the check) and M3-M6 on M6-M9 (H5: not supported in A100 and in the check), "
        "and the other items were not tested" + RV_TAIL)
    n2 = asm.notes(cfg["backtest"], v, cfg["assessments"], run=syn_run(H4=ev.INSUFFICIENT))  # A100's verdicts (A139)
    assert ("M5-2M6+M7 (H4: not supported in A100 but insufficient evidence in the check, exploratory, Max decides, "
            "A138) and M3-M6 on M6-M9 (H5: not supported in A100 and in the check)") in n2["relative value"]
    assert n2["relative value"].count("pull ending") == 2  # each run defined once
    assert ("M5-2M6+M7 (H4: not supported in A100, the pre-registered run, but insufficient evidence in the "
            "extended-sample check on the pull ending 03 Jan 2003, exploratory, Max decides, A138)") not in n2["relative value"]


def test_notes_on_an_ordinary_build_name_a100_only():
    """A139: without --rerun-backtest the notes give A100's recorded verdicts and name no check; the
    relative-value note defines A100 once and tags it (G2)."""
    from crude_dashboard.indicators.futures import loader, runs
    cfg = loader.load_config()
    v = {f"H{i}": ev.NOT_SUPPORTED for i in range(1, 8)}
    n = asm.notes(cfg["backtest"], v, cfg["assessments"], run=runs.frozen_label(cfg))
    assert n["curve state"] == ("a state reading of the last 20 ICE trading days, descriptive and not a forecast "
                                "(the Phase 4 test of spread momentum, H3: not supported in A100, the pre-registered "
                                "run)")
    assert n["relative value"] == (
        RV_HEAD + "Run: " + A100_DEF + "; not rerun on this build, verdicts as recorded in config.toml, A139). The "
        "Phase 4 tests covered only M5-2M6+M7 (H4: not supported in A100) and M3-M6 on M6-M9 (H5: not supported in "
        "A100), and the other items were not tested" + RV_TAIL)
    assert "check" not in n["curve state"] + n["relative value"]


def test_rv_note_on_the_a100_pull_and_other_runs():
    """G2: the tags for the other run kinds (a rerun on A100's own pull, a differing one there, another
    specification, a hypothesis A100 did not test). SYNTHETIC verdicts and pull names."""
    from crude_dashboard.indicators.futures import backtest, loader, runs
    from .test_compare_pulls import OLD_SHA256
    cfg = loader.load_config()
    v = {f"H{i}": ev.NOT_SUPPORTED for i in range(1, 8)}
    spec = backtest.prereg_sha256(cfg)

    def rv(lab):
        return asm.notes(cfg["backtest"], v, cfg["assessments"], run=lab)["relative value"]
    same = runs.run_label(cfg, "A.xlsx", OLD_SHA256, D[-1], v, spec_sha256=spec)
    assert rv(same) == (RV_HEAD + "Run: " + A100_DEF + "), rerun on this build. The Phase 4 tests covered only "
                        "M5-2M6+M7 (H4: not supported in A100) and M3-M6 on M6-M9 (H5: not supported in A100), and "
                        "the other items were not tested" + RV_TAIL)
    diff = runs.run_label(cfg, "A.xlsx", OLD_SHA256, D[-1], {**v, "H5": ev.INSUFFICIENT}, spec_sha256=spec)
    assert rv(diff) == (RV_HEAD + "Runs: " + A100_DEF + "), as recorded in config.toml; this build = its rerun on "
                        "the same pull. The Phase 4 tests covered only M5-2M6+M7 (H4: not supported in A100 and in "
                        "this build) and M3-M6 on M6-M9 (H5: not supported in A100 but insufficient evidence in this "
                        "build, exploratory, Max decides, A138), and the other items were not tested" + RV_TAIL)
    other = runs.run_label(cfg, "S.xlsx", "x", D[-1], v, spec_sha256="SYNTHETIC-other")
    assert rv(other) == (RV_HEAD + "Runs: " + A100_DEF + "); exploratory run = the run on the pull ending 03 Jan "
                         "2003, whose specification differs from the pre-registration (A138). The Phase 4 tests "
                         "covered only M5-2M6+M7 (H4: not supported in A100 and in the exploratory run) and M3-M6 on "
                         "M6-M9 (H5: not supported in A100 and in the exploratory run), and the other items were not "
                         "tested" + RV_TAIL)
    other_diff = runs.run_label(cfg, "S.xlsx", "x", D[-1], {**v, "H4": ev.OPPOSITE}, spec_sha256="SYNTHETIC-other")
    assert ("(H4: not supported in A100 but opposite to prediction, not supported in the exploratory run, "
            "exploratory, Max decides, A138) and M3-M6 on M6-M9 (H5: not supported in A100 and in the exploratory "
            "run)") in rv(other_diff)


def _legs(dis, rows):
    for i, (v, o) in enumerate(rows):
        for k in (1, 2, 3):
            dis.loc[i, [f"ticker_{k}", f"volume_{k}", f"oi_{k}", f"unchanged_{k}"]] = [f"T{k}", v, o, False]
    return dis


def test_report_sensitivity_columns_differ():
    """SYNTHETIC: F1 at 1,500 / 15,000 fails only at double; F2 at 600 / 6,000 fails at the
    minimums and at double but not at half."""
    dis = pd.concat([syn_dis(), syn_dis()], ignore_index=True)
    dis.loc[1, "item"] = "F2"
    dis = _legs(dis, [(1500.0, 15000.0), (600.0, 6000.0)])
    counts = asm.fail_counts(dis, 1000, 10000, [0.5, 1.0, 2.0])
    t = asm.format_report(syn_curve(), dis, syn_dir(), counts, ACFG, HL, NOTES, rv_latest="dislocations")
    assert f"{'F1':<18s}{1:>5d}{'0 (0)':>21s}{0:>9d}{1:>9d}{1:>9d}" in t.splitlines()
    assert f"{'F2':<18s}{1:>5d}{'1 (0)':>21s}{0:>9d}{1:>9d}{1:>9d}" in t.splitlines()


def test_latest_day_data_missing_flows_from_summary_to_report():
    """SYNTHETIC: the middle pair loses its z on the last day, so the last day is data missing
    although the day before is "none"."""
    rv = syn_rv()
    rv.loc[(rv["pair"] == "P-mid") & (rv["date"] == D[2]), "zscore"] = np.nan
    s = asm.summary(syn_curve(), syn_dis().iloc[:0], syn_dir(), rv, syn_cv(), ["P-front"], "rolling", NOTES)
    r = s[s["assessment"] == "relative value"]
    assert r["reading"].tolist() == [None, "none", None]
    latest = r["reading"].iloc[-1]
    counts = asm.fail_counts(syn_dis().iloc[:0], 1000, 10000, [0.5, 1.0, 2.0])
    t = asm.format_report(syn_curve(), syn_dis().iloc[:0], syn_dir(), counts, ACFG, HL, NOTES, rv_latest=latest)
    assert t.splitlines()[5] == "- Relative value: data missing (not every item has its measure on this day)."


def test_none_needs_every_item_measured_and_partial_counts_are_labelled():
    """SYNTHETIC: a second butterfly F2 has no percentile until day 2; a second pair P-back
    none until day 2. Day 1 cannot say "none"; a dislocation on day 1 is labelled partial."""
    rv = pd.concat([syn_rv(), pd.DataFrame({"date": D, "pair": "P-back", "zscore": [np.nan, np.nan, 0.1]})],
                   ignore_index=True)
    cv = pd.concat([syn_cv(), pd.DataFrame({"date": D, "butterfly": "F2", "percentile_rolling": [np.nan, np.nan, 0.5],
                                            "percentile_expanding": 0.5})], ignore_index=True)
    s = asm.summary(syn_curve(), syn_dis().iloc[:0], syn_dir(), rv, cv, ["P-front"], "rolling", NOTES)
    assert s[s["assessment"] == "relative value"]["reading"].tolist() == [None, None, "none"]
    rv2 = rv[rv["pair"] != "P-back"]
    s = asm.summary(syn_curve(), syn_dis().iloc[:0], syn_dir(), rv2, cv, ["P-front"], "rolling", NOTES)
    assert s[s["assessment"] == "relative value"]["reading"].tolist() == [None, None, "none"]  # F2 alone blocks day 1
    s = asm.summary(syn_curve(), syn_dis().iloc[:0], syn_dir(), rv, syn_cv(), ["P-front"], "rolling", NOTES)
    assert s[s["assessment"] == "relative value"]["reading"].tolist() == [None, None, "none"]  # P-back alone too
    d1 = syn_dis()
    d1.loc[0, "date"] = D[1]
    s = asm.summary(syn_curve(), d1, syn_dir(), rv, cv, ["P-front"], "rolling", NOTES)
    r = s[(s["assessment"] == "relative value") & (s["date"] == D[1])].iloc[0]
    assert r["reading"] == "dislocations" and r["items"] == ("F1 unusual: high (pass, possibly stale); "
                                                             + asm.PARTIAL)
    s = _summary()  # day 2 has every item measured: no label
    assert not s["items"].fillna("").str.contains("not every item").any()


def test_report_headline_with_no_flag():
    t = _report(hl={**HL, "flag": None})
    assert "rolling percentile 0.9444, flag none)." in t
