"""Build: Phase 1 tables, the Phase 2 series (ranks, constant maturity, returns) and the report,
written only after validation.

SYNTHETIC pulls. Synthetic contracts have one month of history, so a rolled position can
only be held where the next contract is already priced. The build tests therefore start
the series on 16 Jan 2012 (COG12's last trading day; COH12 is M1 from then) and end the
pull on 6 Feb 2012, before COH12 (expiring 14 Feb) rolls under N = 5 (7 Feb) or N = 2
(10 Feb). One synthetic rank only, so no spread pairs.
"""
import copy
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import build, constant_maturity, curve, loader, returns, signals, validation

from .conftest import NA, syn_blocks, syn_cfg, write_pull

AS_OF = date(2012, 2, 6)


def cfg():
    return _cfg()


def _cfg():
    c = _syn()
    c.pop("backtest")  # Phase 4 needs M1-M12; the synthetic pull has one rank
    return c


def _no_p5(c):
    c.pop("assessments")  # Phase 5 needs M1-M6, M1-M12 and the Phase 4 verdicts; tested separately
    return c


def _syn():
    return _no_p5(syn_cfg(full_curve_start=date(2012, 1, 16),
                   returns={"roll_days_before_expiry": 5, "sensitivity_roll_days": [2],
                            "spread_pairs": [], "fixed_horizons": [1, 5]},
                   headline={"enabled": False, "pair": [1, 2], "change_days": 5, "percentile_window": "rolling",
                             "flag_low": 0.10, "flag_high": 0.90},
                   signals={"shape_pairs": [], "min_prior": 756, "rolling_window": 1260, "tie_decimals": 10,
                            "momentum_horizons": [5, 20, 60], "butterflies": [], "unusual_low": 0.10,
                            "unusual_high": 0.90, "dashboard_flag_window": "rolling", "price_momentum_ranks": [1], "front_back": [],
                            "rv_pairs": [], "rv_flag_z": 2.0, "rv_butterflies": {},
                            "rv_dashboard_exclude": []}))


def pull(root, blocks=None):
    return write_pull(root, syn_blocks(AS_OF) if blocks is None else blocks, AS_OF)


def test_default_paths():
    assert build.DEFAULT_OUT_DIR == paths.PROCESSED_DIR
    assert build.CONTRACTS_NAME == "futures_contracts.csv"
    assert build.DAILY_NAME == "futures_daily.csv"
    assert build.REPORT_NAME == "futures_validation_report.txt"
    assert build.RANKS_NAME == "futures_ranks.csv"
    assert build.CM_NAME == "futures_cm.csv"
    assert build.ROLLED_NAME == "futures_rolled.csv"
    assert build.SPREADS_NAME == "futures_rolled_spreads.csv"
    assert build.FIXED_NAME == "futures_fixed_returns.csv"
    assert build.SHAPE_NAME == "futures_curve_shape.csv"
    assert build.EXTREMITY_NAME == "futures_extremity.csv"
    assert build.MOMENTUM_NAME == "futures_spread_momentum.csv"
    assert build.CURVATURE_NAME == "futures_curvature.csv"
    assert build.PRICE_MOMENTUM_NAME == "futures_price_momentum.csv"
    assert build.HEADLINE_NAME == "futures_headline.csv"
    assert build.RV_NAME == "futures_relative_value.csv"
    assert build.BT_SERIES_NAME == "futures_bt_series.csv"
    assert build.FORWARD_NAME == "futures_forward.csv"
    assert build.BACKTEST_NAME == "futures_backtest.csv"


def test_writes_four_files(tmp_path):
    p = pull(tmp_path / "raw")
    out = tmp_path / "out"
    build.run(p, out, cfg())
    ct = pd.read_csv(out / build.CONTRACTS_NAME)
    daily = pd.read_csv(out / build.DAILY_NAME)
    assert list(ct.columns) == validation.CONTRACT_COLUMNS
    assert list(daily.columns) == validation.DAILY_COLUMNS
    report = (out / build.REPORT_NAME).read_text()
    assert "Dropped rows" in report and "Expiry cross-check" in report and "Coverage" in report
    assert "Closures confirmed by ICE" in report and "Closures inferred from data" in report
    assert "observation, not a rule" in report
    ranks = pd.read_csv(out / build.RANKS_NAME)
    assert list(ranks.columns) == curve.RANK_COLUMNS
    assert ranks["date"].iloc[0] == "2012-01-16" and ranks["date"].iloc[-1] == "2012-02-06"
    assert "== Rank-based M1-M1 (A69) ==" in report
    cm = pd.read_csv(out / build.CM_NAME)
    assert list(cm.columns) == constant_maturity.CM_COLUMNS
    # one synthetic rank only: no tenor can be bracketed, so every value is blank and flagged
    assert cm["cm_price"].isna().all() and cm["flag"].str.startswith("unbracketed").all()
    assert "== Constant maturity (A68) ==" in report
    rolled = pd.read_csv(out / build.ROLLED_NAME)
    assert list(rolled.columns) == returns.ROLLED_COLUMNS
    assert sorted(rolled["n_roll"].unique()) == [2, 5]
    assert set(rolled.loc[rolled["n_roll"] == 2, "role"]) == {"sensitivity"}
    assert list(pd.read_csv(out / build.SPREADS_NAME).columns) == returns.SPREAD_COLUMNS
    assert list(pd.read_csv(out / build.FIXED_NAME).columns) == returns.FIXED_COLUMNS
    assert "== Trade returns (A67, A71) ==" in report and "log returns in percent" in report
    assert list(pd.read_csv(out / build.SHAPE_NAME).columns) == signals.SHAPE_COLUMNS
    assert "== Curve shape (A75, A76) ==" in report
    assert list(pd.read_csv(out / build.EXTREMITY_NAME).columns) == signals.EXTREMITY_COLUMNS
    assert "== Extremity (A76) ==" in report
    assert list(pd.read_csv(out / build.MOMENTUM_NAME).columns) == signals.MOMENTUM_COLUMNS
    assert "== Spread momentum (A79, A84) ==" in report
    assert list(pd.read_csv(out / build.CURVATURE_NAME).columns) == signals.CURVATURE_COLUMNS
    assert "== Curvature (A77, A88) ==" in report and "Dashboard flag: rolling window" in report
    pmom = pd.read_csv(out / build.PRICE_MOMENTUM_NAME)
    assert list(pmom.columns) == signals.PRICE_MOMENTUM_COLUMNS
    assert "== Price momentum (A79) ==" in report
    assert "== Headline (A80, A88, A91) ==" in report and "headline disabled in config" in report
    assert not (out / build.HEADLINE_NAME).exists()
    assert list(pd.read_csv(out / build.RV_NAME).columns) == signals.RV_COLUMNS
    assert "== Relative value (A78, A91, A93) ==" in report


def test_rank_series_failure_writes_nothing(tmp_path):
    """Default synthetic pull: on 15 Dec 2011 (COF12's last trading day) M1 is COG12,
    which has no row yet, so the rank series stops the build."""
    out = tmp_path / "out"
    with pytest.raises(DataError, match="COG12 has no price on 2011-12-15"):
        build.run(write_pull(tmp_path / "raw"), out, syn_cfg())
    assert not out.exists() or not any(out.iterdir())


def test_blanks_written_as_empty(tmp_path):
    b = syn_blocks(AS_OF)
    b["COG12"][5][2] = NA
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw", b), out, cfg())
    text = (out / build.DAILY_NAME).read_text() + (out / build.RANKS_NAME).read_text()
    for token in ("nan", "NaN", "<NA>", "NaT", "None", NA):
        assert token not in text, token


def test_deterministic(tmp_path):
    p = pull(tmp_path / "raw")
    build.run(p, tmp_path / "a", cfg())
    build.run(p, tmp_path / "b", cfg())
    for name in (build.CONTRACTS_NAME, build.DAILY_NAME, build.RANKS_NAME, build.CM_NAME, build.ROLLED_NAME,
                 build.SPREADS_NAME, build.FIXED_NAME, build.SHAPE_NAME, build.EXTREMITY_NAME, build.MOMENTUM_NAME, build.CURVATURE_NAME,
                 build.PRICE_MOMENTUM_NAME, build.REPORT_NAME):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_nothing_written_on_failure(tmp_path):
    b = syn_blocks(AS_OF)
    b["COG12"][5][1] = NA
    out = tmp_path / "out"
    with pytest.raises(DataError):
        build.run(pull(tmp_path / "raw", b), out, cfg())
    assert not out.exists() or not any(out.iterdir())


def test_jump_check_failure_writes_nothing(tmp_path, monkeypatch):
    def fail(*a, **k):
        raise DataError("synthetic jump-check failure")
    monkeypatch.setattr(constant_maturity, "jump_check", fail)
    out = tmp_path / "out"
    with pytest.raises(DataError, match="synthetic jump-check failure"):
        build.run(pull(tmp_path / "raw"), out, cfg())
    assert not out.exists() or not any(out.iterdir())


def test_disabled_headline_removes_a_stale_file(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / build.HEADLINE_NAME).write_text("stale\n")
    build.run(pull(tmp_path / "raw"), out, cfg())
    assert not (out / build.HEADLINE_NAME).exists()


def test_enabled_headline_with_missing_pair_stops_and_writes_nothing(tmp_path):
    c = cfg()
    c["headline"] = dict(c["headline"], enabled=True)
    out = tmp_path / "out"
    with pytest.raises(DataError, match="headline: M1-M2 is not in the curve-shape table"):
        build.run(pull(tmp_path / "raw"), out, c)
    assert not out.exists() or not any(out.iterdir())


def test_real_config_enables_the_headline():
    from crude_dashboard.indicators.futures import loader
    h = loader.load_config()["headline"]
    assert h["enabled"] is True


def test_no_backtest_config_writes_no_phase4_file_and_removes_a_stale_one(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    for name in (build.BT_SERIES_NAME, build.FORWARD_NAME, build.BACKTEST_NAME):
        (out / name).write_text("stale\n")
    build.run(pull(tmp_path / "raw"), out, cfg())
    assert not any((out / n).exists() for n in build.PHASE4_NAMES)
    assert build.BT_REPORT_NAME in build.PHASE4_NAMES
    assert "Phase 4 backtest not configured" in (out / build.REPORT_NAME).read_text()


def _bt_cfg():
    c = _syn()
    c["backtest"]["extra_spread_pairs"] = []
    # SYNTHETIC pre-registration record for this changed [backtest]: the build stops when the SHA-256 is not the
    # recorded one (A139 Q4), so the synthetic Phase 4 tests record their own
    from crude_dashboard.indicators.futures import backtest
    c["prereg_run"] = {**c["prereg_run"], "prereg_sha256": backtest.prereg_sha256(c)}
    return c


def _fake_run(monkeypatch):
    """The one-rank synthetic pull has no M1-M6 etc., so the hypothesis run is replaced by a
    SYNTHETIC one-row result."""
    from crude_dashboard.indicators.futures import backtest
    row = dict.fromkeys(backtest.RESULT_COLUMNS)
    row.update(hypothesis="H1", role="primary", part="full", verdict="not supported", statistic=0.01)
    res = pd.DataFrame([row], columns=backtest.RESULT_COLUMNS)
    monkeypatch.setattr(backtest, "run", lambda *a, **k: (res, {}))
    monkeypatch.setattr(backtest, "format_report", lambda *a, **k: "SYNTHETIC plain-English report")
    return res


def test_backtest_series_written_with_blanks_and_deterministic(tmp_path, monkeypatch):
    """The synthetic pull has one rank, so phase4_series is replaced by a SYNTHETIC frame
    with a blank first change; the build must write it as is, blanks as empty fields."""
    from crude_dashboard.indicators.futures import forward
    fake = pd.DataFrame({"series": ["M2-M3"] * 2, "kind": "spread", "date": [date(2012, 1, 16), date(2012, 1, 17)],
                         "tickers": "COG12/COH12", "prev_date": [None, date(2012, 1, 16)],
                         "chg_usd_bbl": [float("nan"), 0.25], "chained_usd_bbl": [0.0, 0.25],
                         "unchanged": False, "roll_after_close": False,
                         "price_available_from": [date(2012, 1, 17), date(2012, 1, 18)]})[forward.SERIES_COLUMNS]
    monkeypatch.setattr(forward, "phase4_series", lambda *a, **k: fake)
    monkeypatch.setattr(forward, "target_series", lambda *a, **k: {})
    monkeypatch.setattr(forward, "forward_table", lambda *a, **k: pd.DataFrame(columns=forward.FORWARD_COLUMNS))
    _fake_run(monkeypatch)
    p = pull(tmp_path / "raw")
    a, b = tmp_path / "a", tmp_path / "b"
    build.run(p, a, _bt_cfg(), rerun_backtest=True)
    build.run(p, b, _bt_cfg(), rerun_backtest=True)
    text = (a / build.BT_SERIES_NAME).read_bytes()
    assert text == (b / build.BT_SERIES_NAME).read_bytes() and b"\r" not in text
    lines = text.decode().splitlines()
    assert lines[0] == ",".join(forward.SERIES_COLUMNS)
    assert lines[1] == "M2-M3,spread,2012-01-16,COG12/COH12,,,0.0,False,False,2012-01-17"
    assert "Phase 4 rolled spreads and butterflies" in (a / build.REPORT_NAME).read_text()


def test_backtest_series_failure_writes_nothing(tmp_path):
    c = _bt_cfg()
    c["backtest"]["extra_spread_pairs"] = [[1, 2]]  # the synthetic pull has M1 only
    from crude_dashboard.indicators.futures import backtest
    c["prereg_run"] = {**c["prereg_run"], "prereg_sha256": backtest.prereg_sha256(c)}  # SYNTHETIC record (A139)
    out = tmp_path / "out"
    with pytest.raises(DataError, match="M2 is not in the rolled series"):
        build.run(pull(tmp_path / "raw"), out, c, rerun_backtest=True)
    assert not out.exists() or not any(out.iterdir())


def test_forward_table_written_on_the_synthetic_pull(tmp_path, monkeypatch):
    """One synthetic rank: the only target is the rolled M1; every horizon, entry t+1."""
    from crude_dashboard.indicators.futures import forward
    _fake_run(monkeypatch)
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw"), out, _bt_cfg(), rerun_backtest=True)
    f = pd.read_csv(out / build.FORWARD_NAME, keep_default_na=False)
    assert list(f.columns) == forward.FORWARD_COLUMNS
    assert set(f["series"]) == {"M1"} and sorted(set(f["horizon_days"])) == [1, 5, 10, 20, 40, 60]
    d = sorted(set(f["date"]))
    one = f[f["horizon_days"] == 1]
    assert one["entry_date"].iloc[0] == d[1] and one["exit_date"].iloc[0] == d[2]
    assert (f[f["horizon_days"] == 60]["fwd"] == "").all()  # the synthetic pull is shorter than 61 days
    assert "Phase 4 forward values" in (out / build.REPORT_NAME).read_text()


def test_forward_table_failure_writes_nothing(tmp_path, monkeypatch):
    from crude_dashboard.indicators.futures import forward

    def fail(*a, **k):
        raise DataError("data missing: no positive M1 price on an entry day (SYNTHETIC)")
    monkeypatch.setattr(forward, "forward_table", fail)
    out = tmp_path / "out"
    with pytest.raises(DataError, match="SYNTHETIC"):
        build.run(pull(tmp_path / "raw"), out, _bt_cfg(), rerun_backtest=True)
    assert not out.exists() or not any(out.iterdir())


def test_backtest_results_written(tmp_path, monkeypatch):
    from crude_dashboard.indicators.futures import backtest
    res = _fake_run(monkeypatch)
    monkeypatch.setattr(backtest, "format_section", lambda *a, **k: "== Phase 4 backtest: SYNTHETIC ==")
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw"), out, _bt_cfg(), rerun_backtest=True)
    got = pd.read_csv(out / build.BACKTEST_NAME, keep_default_na=False)
    assert list(got.columns) == backtest.RESULT_COLUMNS and got["verdict"].tolist() == ["not supported"]
    assert "== Phase 4 backtest: SYNTHETIC ==" in (out / build.REPORT_NAME).read_text()
    assert (out / build.BT_REPORT_NAME).read_text() == "SYNTHETIC plain-English report\n"  # P4.6, A102


def test_missing_hypothesis_signal_stops_the_build_and_writes_nothing(tmp_path):
    out = tmp_path / "out"
    with pytest.raises(DataError, match="curve shape M1-M6 is not in the Phase 3 tables"):
        build.run(pull(tmp_path / "raw"), out, _bt_cfg(), rerun_backtest=True)
    assert not out.exists() or not any(out.iterdir())


def _fake_curve(mom, *a, **k):
    from crude_dashboard.indicators.futures import assessments as asm
    d = [date(2012, 2, 3), date(2012, 2, 6)]  # SYNTHETIC: the pull's last two ICE days
    return pd.DataFrame({"date": d, "reading": [None, asm.NEUTRAL], "pair": "M1-M6", "horizon_days": 20,
                         "base_date": d, "chg_usd_bbl": [float("nan"), 0.5], "chg_pct_m1": [float("nan"), 0.6],
                         "window": "rolling", "percentile": [float("nan"), 0.5],
                         "status": ["data missing", "ok"], "price_available_from": d})[asm.CURVE_COLUMNS]


def _p5_cfg():
    c = _bt_cfg()
    c["assessments"] = copy.deepcopy(loader.load_config()["assessments"])
    return c


def test_phase5_files_written_and_removed(tmp_path, monkeypatch):
    """SYNTHETIC: the one-rank pull has no M1-M6, so the Phase 4 run and the curve state are
    replaced; the build must write the three Phase 5 files, and remove them when
    [assessments] is absent."""
    from crude_dashboard.indicators.futures import assessments as asm, backtest, evaluation as ev
    res = _fake_run(monkeypatch)
    prim = {f"H{i}": {"verdict": ev.NOT_SUPPORTED} for i in range(1, 8)}
    monkeypatch.setattr(backtest, "run", lambda *a, **k: (res, prim))
    monkeypatch.setattr(backtest, "format_section", lambda *a, **k: "== Phase 4 backtest: SYNTHETIC ==")

    monkeypatch.setattr(asm, "curve_state", _fake_curve)
    real_summary = asm.summary

    def summary_first_day_none(*a, **k):
        """SYNTHETIC: the first day reads "none", the last stays "data missing" (no pairs), so
        the report line shows which day's reading the build hands over."""
        s = real_summary(*a, **k)
        i = s.index[s["assessment"] == "relative value"][0]
        s.loc[i, ["reading", "status"]] = ["none", "ok"]
        return s
    monkeypatch.setattr(asm, "summary", summary_first_day_none)
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw"), out, _p5_cfg(), rerun_backtest=True)
    s = pd.read_csv(out / build.ASSESS_NAME, keep_default_na=False)
    assert list(s.columns) == asm.ASSESS_COLUMNS and len(s) == 6
    assert s["assessment"].tolist() == list(asm.ASSESSMENTS) * 2
    assert s.loc[s["assessment"] == "directional", "reading"].tolist() == ["no evidence"] * 2
    assert list(pd.read_csv(out / build.DIS_NAME).columns) == asm.DIS_COLUMNS
    text = (out / build.ASSESS_REPORT_NAME).read_text()
    assert "- Curve state: NEUTRAL." in text and "- Directional: NO EVIDENCE." in text
    assert "- Relative value: data missing (not every item has its measure on this day)." in text.splitlines()
    build.run(pull(tmp_path / "raw2"), out, _bt_cfg())
    assert not any((out / n).exists() for n in build.PHASE5_NAMES)


def test_phase5_without_phase4_stops_and_writes_nothing(tmp_path):
    c = _cfg()
    c["assessments"] = copy.deepcopy(loader.load_config()["assessments"])
    out = tmp_path / "out"
    with pytest.raises(DataError, match="Phase 4 verdicts"):
        build.run(pull(tmp_path / "raw"), out, c)
    assert not out.exists() or not any(out.iterdir())


# Block (g), G1 (A139): the backtest reruns only with --rerun-backtest; verdicts frozen in config.toml

NOT_RERUN = [
    "== Phase 4 backtest ==",
    "Not rerun on this build (A138, A139): the assessments use A100's verdicts, frozen in config.toml [prereg_run] "
    "(pull ending 28 Oct 2026, bloomberg_futures_asof_2026-10-28.xlsx): H1 not supported; H2 not supported; "
    "H3 {h3}; H4 not supported; H5 not supported; H6 not supported; H7 not supported.",
    "The Phase 4 files in the output folder (futures_bt_series.csv, futures_forward.csv, futures_backtest.csv, "
    "futures_backtest_report.txt) are left as the last build run with --rerun-backtest wrote them, if any; the "
    "backtest report names its pull.",
    "To rerun the backtest: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build --rerun-backtest"]


def _no_phase4_work(monkeypatch):
    """Every Phase 4 computation fails the test if an ordinary build calls it."""
    from crude_dashboard.indicators.futures import backtest, forward

    def called(*a, **k):
        raise AssertionError("an ordinary build ran Phase 4 work (A139)")
    for mod, name in ((forward, "phase4_series"), (forward, "target_series"), (forward, "forward_table"),
                      (backtest, "run"), (backtest, "format_section"), (backtest, "format_report")):
        monkeypatch.setattr(mod, name, called)


def test_ordinary_build_does_no_phase4_work_and_says_so(tmp_path, monkeypatch):
    _no_phase4_work(monkeypatch)
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw"), out, _bt_cfg())
    text = (out / build.REPORT_NAME).read_text()
    assert "\n".join(NOT_RERUN).format(h3="not supported") in text
    assert text.rstrip("\n").endswith("\n".join(NOT_RERUN).format(h3="not supported"))


def test_ordinary_build_on_a_fresh_folder_writes_no_phase4_file(tmp_path, monkeypatch):
    """Max (A139): an ordinary build works on a fresh checkout with no Phase 4 files present."""
    _no_phase4_work(monkeypatch)
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw"), out, _bt_cfg())
    assert (out / build.REPORT_NAME).exists() and (out / build.RV_NAME).exists()
    assert not any((out / n).exists() for n in build.PHASE4_NAMES)


def test_ordinary_build_leaves_phase4_files_untouched(tmp_path, monkeypatch):
    """Q1 (A139): neither rewritten nor removed."""
    _no_phase4_work(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    for n in build.PHASE4_NAMES:
        (out / n).write_bytes(f"SYNTHETIC earlier {n}\r\n".encode())
    build.run(pull(tmp_path / "raw"), out, _bt_cfg())
    assert all((out / n).read_bytes() == f"SYNTHETIC earlier {n}\r\n".encode() for n in build.PHASE4_NAMES)


@pytest.mark.parametrize("rerun", [False, True])
def test_another_prereg_sha256_stops_every_build_and_writes_nothing(tmp_path, rerun):
    """Q4 (A139): ordinary and --rerun-backtest builds alike."""
    c = _syn()
    c["backtest"]["extra_spread_pairs"] = []  # [backtest] changed, [prereg_run] still records A100's SHA-256
    out = tmp_path / "out"
    with pytest.raises(DataError, match="pre-registration SHA-256"):
        build.run(pull(tmp_path / "raw"), out, c, rerun_backtest=rerun)
    assert not out.exists() or not any(out.iterdir())


def test_real_config_passes_the_prereg_check():
    from crude_dashboard.indicators.futures import backtest
    c = loader.load_config()
    assert backtest.prereg_sha256(c) == c["prereg_run"]["prereg_sha256"]


def test_ordinary_build_assessments_use_the_recorded_verdicts(tmp_path, monkeypatch):
    """A139: the directional reading, its items and the notes come from [prereg_run] (SYNTHETIC record: H3
    insufficient evidence), with no Phase 4 work at all."""
    from crude_dashboard.indicators.futures import assessments as asm
    _no_phase4_work(monkeypatch)
    monkeypatch.setattr(asm, "curve_state", _fake_curve)
    c = _p5_cfg()
    c["prereg_run"] = {**c["prereg_run"], "verdicts": {**c["prereg_run"]["verdicts"], "H3": "insufficient evidence"}}
    out = tmp_path / "out"
    build.run(pull(tmp_path / "raw"), out, c)
    s = pd.read_csv(out / build.ASSESS_NAME, keep_default_na=False)
    d = s[s["assessment"] == "directional"]
    assert d["reading"].tolist() == ["no evidence"] * 2
    assert (d["items"] == "H1 not supported; H2 not supported; H3 insufficient evidence; H4 not supported; "
                          "H5 not supported; H6 not supported; H7 not supported").all()
    assert (d["note"] == "no futures signal passed the pre-registered Phase 4 backtest (A100, pull ending 28 Oct "
                         "2026); not rerun on this build, verdicts as recorded in config.toml (A139); bullish, "
                         "neutral and bearish are not shown").all()
    cs = s[s["assessment"] == "curve state"]["note"].iloc[-1]
    assert cs.endswith("(the Phase 4 test of spread momentum, H3: insufficient evidence in A100, the pre-registered "
                       "run)")
    assert "\n".join(NOT_RERUN).format(h3="insufficient evidence") in (out / build.REPORT_NAME).read_text()
    assert not any((out / n).exists() for n in build.PHASE4_NAMES)


def _rerun_with(monkeypatch, **over):
    """SYNTHETIC Phase 4 rerun whose primary verdicts are A100's with over applied."""
    from crude_dashboard.indicators.futures import assessments as asm, backtest, evaluation as ev
    res = _fake_run(monkeypatch)
    prim = {f"H{i}": {"verdict": ev.NOT_SUPPORTED} for i in range(1, 8)}
    for h, v in over.items():
        prim[h] = {"verdict": v}
    monkeypatch.setattr(backtest, "run", lambda *a, **k: (res, prim))
    monkeypatch.setattr(backtest, "format_section", lambda *a, **k: "== Phase 4 backtest: SYNTHETIC ==")
    monkeypatch.setattr(asm, "curve_state", _fake_curve)


@pytest.mark.parametrize("over, n", [({"H2": "supported"}, 2), ({"H5": "insufficient evidence"}, 1), ({}, 0)])
def test_rerun_that_differs_warns_and_does_not_stop(tmp_path, monkeypatch, over, n):
    """Q3 (A139): a supported or differing rerun verdict gives a warning line, never a stop, and never reaches the
    directional reading or items (A100's frozen verdicts do)."""
    _rerun_with(monkeypatch, **over)
    out, warned = tmp_path / "out", []
    build.run(pull(tmp_path / "raw"), out, _p5_cfg(), rerun_backtest=True, warn=warned.append)
    assert len(warned) == n and all(w.startswith("WARNING: the Phase 4 rerun ") for w in warned)
    if "H2" in over:
        assert "finds H2 supported" in warned[0]
    s = pd.read_csv(out / build.ASSESS_NAME, keep_default_na=False)
    d = s[s["assessment"] == "directional"]
    assert (d["reading"] == "no evidence").all()
    assert (d["items"] == "; ".join(f"H{i} not supported" for i in range(1, 8))).all()
    assert (out / build.BACKTEST_NAME).exists()


def test_default_warning_goes_to_stderr(tmp_path, monkeypatch, capsys):
    _rerun_with(monkeypatch, H2="supported")
    build.run(pull(tmp_path / "raw"), tmp_path / "out", _p5_cfg(), rerun_backtest=True)
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 2 and err[0].startswith("WARNING: the Phase 4 rerun ") and "finds H2 supported" in err[0]


@pytest.mark.parametrize("argv, rerun", [([], False), (["--rerun-backtest"], True)])
def test_command_line_option(tmp_path, monkeypatch, capsys, argv, rerun):
    """--rerun-backtest is the only way to rerun Phase 4 (A139); warnings are printed after the report, on
    stderr."""
    seen = {}

    def fake(p, out_dir, cfg=None, *, rerun_backtest=False, warn=None):
        seen["rerun"] = rerun_backtest
        (out_dir / build.REPORT_NAME).write_text("SYNTHETIC report\n")
        warn("WARNING: SYNTHETIC")
    monkeypatch.setattr(build, "run", fake)
    out = tmp_path / "o"
    out.mkdir()
    assert build.main(argv + ["--out-dir", str(out)]) == 0
    assert seen["rerun"] is rerun
    got = capsys.readouterr()
    assert got.out == "SYNTHETIC report\n\n" and got.err == "WARNING: SYNTHETIC\n"
