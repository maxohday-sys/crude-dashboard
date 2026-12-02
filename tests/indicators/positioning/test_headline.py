"""Dashboard headline (readiness block R2-R4): one row for managed-money net as % of OI.

SYNTHETIC data: six Tuesdays from 2011-01-04 built by test_levels.make_futonly, with
open interest fixed at 1,000 and managed-money short at 40, so net = long - 40 and the
share of OI is net / 10 (in percent). Windows are shrunk in config (expanding minimum
2, rolling 3) so the percentiles can be worked by hand.
"""
from dataclasses import asdict, fields
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.output import IndicatorOutput
from crude_dashboard.indicators.positioning import build, headline, levels

from .test_levels import make_futonly, tuesdays

MEASURE = "pct_oi_m_money_net"
LONGS = [120, 125, 135, 125, 140, 130]  # net 80, 85, 95, 85, 100, 90 -> % of OI 8.0 ... 9.0
OUTPUT_FIELDS = [f.name for f in fields(IndicatorOutput)]


@pytest.fixture
def small(cfg):
    cfg["percentiles"]["min_prior"] = 2
    cfg["percentiles"]["rolling_window"] = 3
    cfg["headline"]["percentile_window"] = "rolling3"
    return cfg


def table(cfg, longs=LONGS):
    rows = [{"m_money_long": x} for x in longs]
    return levels.build_table(make_futonly(tuesdays(date(2011, 1, 4), len(longs)), rows), cfg)


# --- indicator_output gains a window (default unchanged) --------------------------

def test_indicator_output_rolling_window(small):
    t = table(small)
    # latest 9.0; prior 8.0, 8.5, 9.5, 8.5, 10.0
    assert levels.indicator_output(t, MEASURE, cfg=small).percentile == pytest.approx(3 / 5)
    assert levels.indicator_output(t, MEASURE, cfg=small, window="expanding").percentile == pytest.approx(3 / 5)
    # rolling 3: prior 9.5, 8.5, 10.0 -> one below
    assert levels.indicator_output(t, MEASURE, cfg=small, window="rolling3").percentile == pytest.approx(1 / 3)


def test_indicator_output_rolling_needs_a_full_window(small):
    t = table(small)
    assert levels.indicator_output(t, MEASURE, cfg=small, window="rolling3", as_of=date(2011, 1, 18)).percentile is None
    # 2011-01-25: prior 8.0, 8.5, 9.5; current 8.5 -> (1 + 0.5) / 3
    out = levels.indicator_output(t, MEASURE, cfg=small, window="rolling3", as_of=date(2011, 1, 25))
    assert out.percentile == pytest.approx(0.5)


def test_indicator_output_unknown_window(small):
    with pytest.raises(ValueError, match="window"):
        levels.indicator_output(table(small), MEASURE, cfg=small, window="rolling260")


# --- the headline row -------------------------------------------------------------

def test_config_headline_is_managed_money_share_rolling260(cfg):
    hc = cfg["headline"]
    assert hc["measure"] == MEASURE
    assert hc["percentile_window"] == f"rolling{cfg['percentiles']['rolling_window']}" == "rolling260"


def test_headline_is_one_row_with_named_window_columns(small):
    row = headline.headline(table(small), small)
    assert len(row) == 1
    assert list(row.columns) == headline.columns(small)
    assert list(row.columns)[:len(OUTPUT_FIELDS)] == OUTPUT_FIELDS
    for c in ("percentile_window", "percentile_expanding", "n_prior_expanding",
              "percentile_rolling3", "n_prior_rolling3", "flag_window", "flag_expanding", "flag_rolling3",
              "known_issue", "change_unit"):
        assert c in row.columns, c


def test_headline_equals_indicator_output(small):
    t = table(small)
    row = headline.headline(t, small).iloc[0]
    out = levels.indicator_output(t, MEASURE, cfg=small, window="rolling3")
    for k, v in asdict(out).items():
        if k == "flag":  # R3: flag is the dashboard flag; indicator_output's label is known_issue
            assert row["known_issue"] == v and row["flag"] == row["flag_rolling3"]
            continue
        assert row[k] == v, k
    assert row["percentile"] == pytest.approx(1 / 3)
    assert row["percentile_window"] == "rolling3"


def test_headline_carries_the_known_issue_label(small):
    """A synthetic known issue inside the latest row's 3-week change window."""
    small["known_issues"] = [{"id": "T1", "date": date(2011, 1, 25), "fields": ["m_money_long"],
                              "affects": ["pct_oi_*"], "note": "SYNTHETIC issue"}]
    t = table(small)
    row = headline.headline(t, small).iloc[0]
    label = levels.indicator_output(t, MEASURE, cfg=small, window="rolling3").flag
    assert label is not None and label.startswith("T1 (2011-01-25): SYNTHETIC issue")
    assert row["known_issue"] == label  # R3 moved the label out of flag


def test_both_windows_alongside(small):
    row = headline.headline(table(small), small).iloc[0]
    assert row["percentile_expanding"] == pytest.approx(3 / 5)
    assert row["n_prior_expanding"] == 5
    assert row["percentile_rolling3"] == pytest.approx(1 / 3)
    assert row["n_prior_rolling3"] == 3
    assert row["percentile"] == row["percentile_rolling3"]


def test_headline_values(small):
    row = headline.headline(table(small), small).iloc[0]
    assert row["name"] == "positioning.pct_oi_m_money_net"
    assert row["value"] == pytest.approx(9.0)
    assert row["change_since_last_period"] == pytest.approx(-1.0)  # 10.0 -> 9.0, percentage points
    assert row["as_of_date"] == date(2011, 2, 8)
    assert row["available_from"] == date(2011, 2, 14)
    assert row["frequency"] == "weekly" and row["status"] == "ok"
    assert row["source"] == "ICE Futures Europe COT, Brent, FutOnly, Managed Money"
    assert row["change_unit"] == "percentage points of open interest, change over 1 week"


def test_headline_blank_percentiles_before_the_windows(small):
    row = headline.headline(table(small, LONGS[:2]), small).iloc[0]
    assert row["percentile"] is None and row["percentile_expanding"] is None
    assert row["percentile_rolling3"] is None
    assert row["n_prior_expanding"] == 1 and row["n_prior_rolling3"] == 1
    assert row["status"] == "ok"  # the value exists (A21)


def test_headline_uses_only_rows_to_the_latest_week(small):
    """Truncate and recompute: the row for week t ignores later weeks."""
    t = table(small)
    early = headline.headline(t.iloc[:4], small).iloc[0]
    late = headline.headline(t, small, as_of=date(2011, 1, 25)).iloc[0]
    pd.testing.assert_series_equal(early, late)


def test_headline_window_must_be_known(small):
    small["headline"]["percentile_window"] = "rolling9"
    with pytest.raises(ValueError, match="window"):
        headline.headline(table(small), small)


# --- written by the build ---------------------------------------------------------

def test_build_writes_headline_next_to_table(tmp_path):
    from .test_build import run
    run(tmp_path / "t.csv")
    p = tmp_path / build.HEADLINE_NAME
    assert build.HEADLINE_NAME == "positioning_headline.csv"
    assert p.is_file()
    text = p.read_text()
    assert text.endswith("\n") and "\r" not in text
    for token in ("nan", "NaN", "<NA>", "NaT", "None"):
        assert token not in text, token


def test_headline_file_round_trip(tmp_path):
    from .test_build import run
    from crude_dashboard.indicators.positioning import loader
    from .conftest import FIXTURE_DIR
    run(tmp_path / "t.csv")
    cfg = loader.load_config()
    t = levels.build_table(loader.load(FIXTURE_DIR, cfg).futonly, cfg)
    pd.testing.assert_frame_equal(build.read_headline(tmp_path / build.HEADLINE_NAME, cfg),
                                  headline.headline(t, cfg))


def test_headline_round_trip_with_percentiles(small, tmp_path):
    """Non-blank float percentiles, ints and dates survive the write and read."""
    head = headline.headline(table(small), small)
    assert head.iloc[0]["percentile_expanding"] is not None
    p = tmp_path / build.HEADLINE_NAME
    build._write(head, p)
    back = build.read_headline(p, small)
    pd.testing.assert_frame_equal(back, head)
    r = back.iloc[0]
    assert type(r["percentile"]) is float and type(r["percentile_expanding"]) is float
    assert type(r["n_prior_rolling3"]) is int and type(r["as_of_date"]) is date
    assert type(r["percentile_window"]) is str


def test_headline_file_deterministic(tmp_path):
    from .test_build import run
    run(tmp_path / "a" / "t.csv")
    run(tmp_path / "b" / "t.csv")
    assert (tmp_path / "a" / build.HEADLINE_NAME).read_bytes() == (tmp_path / "b" / build.HEADLINE_NAME).read_bytes()


# --- R3: unusual flag per window, dashboard flag from rolling-260 ------------------

LOW_TOO = LONGS + [110]  # adds 7.0% of OI, below every earlier week


def test_config_flag_bounds_are_the_futures_bounds(cfg):
    assert cfg["headline"]["flag_low"] == 0.10 and cfg["headline"]["flag_high"] == 0.90


@pytest.mark.parametrize("p, label", [
    (0.10, "low"), (0.0999999, "low"), (0.0, "low"), (0.1000001, None),
    (0.90, "high"), (0.9000001, "high"), (1.0, "high"), (0.8999999, None),
    (0.5, None), (None, None), (float("nan"), None),
])
def test_level_flag_bounds_inclusive(p, label):
    assert headline.level_flag(p, 0.10, 0.90) == label


def test_flag_history_by_hand(small):
    h = headline.flag_history(table(small, LOW_TOO), small)
    assert list(h.columns) == ["as_of_date", "available_from", "percentile_expanding", "percentile_rolling3",
                               "flag_expanding", "flag_rolling3"]
    # % of OI 8.0, 8.5, 9.5, 8.5, 10.0, 9.0, 7.0
    assert list(h["flag_expanding"]) == [None, None, "high", None, "high", None, "low"]
    assert list(h["flag_rolling3"]) == [None, None, None, None, "high", None, "low"]


def test_flag_blank_before_the_first_rolling_percentile(small):
    h = headline.flag_history(table(small, LOW_TOO), small)
    first = h["percentile_rolling3"].first_valid_index()
    assert first == 3  # needs exactly 3 prior weeks
    assert h["flag_rolling3"].iloc[:first].isna().all()
    assert h["flag_expanding"].iloc[2] == "high"  # expanding already flags where rolling cannot


def test_flags_at_exactly_the_bounds(cfg):
    """Prior % of OI 1..10 (rolling 10): 1.5 has 1 of 10 below = 0.10, 9.5 has 9 of 10 = 0.90."""
    cfg["percentiles"]["min_prior"] = 10
    cfg["percentiles"]["rolling_window"] = 10
    cfg["headline"]["percentile_window"] = "rolling10"
    base = [40 + 10 * k for k in range(1, 11)]  # net 10..100 -> 1.0..10.0
    for extra, label, p in ((55, "low", 0.10), (135, "high", 0.90)):
        h = headline.flag_history(table(cfg, base + [extra]), cfg)
        assert h["percentile_rolling10"].iloc[-1] == p and h["percentile_expanding"].iloc[-1] == p
        assert h["flag_rolling10"].iloc[-1] == label and h["flag_expanding"].iloc[-1] == label


def test_flag_shares_by_hand(small):
    s = headline.flag_shares(headline.flag_history(table(small, LOW_TOO), small), small).set_index("window")
    assert list(s.index) == ["expanding", "rolling3"]
    e, r = s.loc["expanding"], s.loc["rolling3"]
    assert (e["n_weeks"], e["n_with_percentile"], e["n_low"], e["n_high"], e["n_flagged"]) == (7, 5, 1, 2, 3)
    assert e["share_flagged"] == pytest.approx(3 / 5) and e["first_week"] == date(2011, 1, 18)
    assert (r["n_with_percentile"], r["n_low"], r["n_high"], r["n_flagged"]) == (4, 1, 1, 2)
    assert r["share_flagged"] == pytest.approx(2 / 4) and r["first_week"] == date(2011, 1, 25)
    assert r["share_low"] == pytest.approx(1 / 4) and r["share_high"] == pytest.approx(1 / 4)


def test_headline_dashboard_flag_is_the_rolling_flag(small):
    t = table(small, LOW_TOO)
    row = headline.headline(t, small).iloc[0]
    assert row["flag_window"] == "rolling3"
    assert row["flag_expanding"] == "low" and row["flag_rolling3"] == "low"
    assert row["flag"] == row["flag_rolling3"]
    row = headline.headline(t, small, as_of=date(2011, 1, 18)).iloc[0]
    assert row["flag_expanding"] == "high" and row["flag_rolling3"] is None and row["flag"] is None


def test_headline_flag_matches_history(small):
    t = table(small, LOW_TOO)
    h = headline.flag_history(t, small)
    for i, d in enumerate(h["as_of_date"]):
        row = headline.headline(t, small, as_of=d).iloc[0]
        for c in ("percentile_expanding", "percentile_rolling3", "flag_expanding", "flag_rolling3"):
            assert row[c] == h[c].iloc[i] or (row[c] is None and pd.isna(h[c].iloc[i])), (d, c)


def test_known_issue_in_its_own_column(small):
    small["known_issues"] = [{"id": "T1", "date": date(2011, 1, 25), "fields": ["m_money_long"],
                              "affects": ["pct_oi_*"], "note": "SYNTHETIC issue"}]
    t = table(small, LOW_TOO)
    row = headline.headline(t, small).iloc[0]
    assert row["known_issue"] == levels.indicator_output(t, MEASURE, cfg=small, window="rolling3").flag
    assert row["known_issue"].startswith("T1 (2011-01-25)")
    assert row["flag"] == "low"  # the dashboard flag, not the label


def test_headline_needs_a_share_of_oi_measure(small):
    small["headline"]["measure"] = "m_money_net"
    with pytest.raises(DataError, match="share of OI"):
        headline.headline(table(small), small)


def test_flag_bounds_must_be_ordered(small):
    small["headline"]["flag_low"] = 0.9
    small["headline"]["flag_high"] = 0.1
    with pytest.raises(DataError, match="flag_low"):
        headline.headline(table(small), small)


# --- R3 round 2: the shares report and command, and flags surviving the file --------

SHARES_TEXT = (
    "Unusual-flag shares for pct_oi_m_money_net (level), low at or below 0.1, high at or above 0.9; "
    "share of weeks that have a percentile in that window\n"
    "expanding: 5 of 7 weeks have a percentile (from 2011-01-18); low 1, high 2, flagged 3 = 0.600000 "
    "(low 0.200000, high 0.400000)\n"
    "rolling3: 4 of 7 weeks have a percentile (from 2011-01-25); low 1, high 1, flagged 2 = 0.500000 "
    "(low 0.250000, high 0.250000)")


def test_format_shares_exact_text(small):
    s = headline.flag_shares(headline.flag_history(table(small, LOW_TOO), small), small)
    assert headline.format_shares(s, small) == SHARES_TEXT


def test_format_shares_window_without_percentiles(small):
    s = headline.flag_shares(headline.flag_history(table(small, LONGS[:2]), small), small)
    assert s["share_flagged"].isna().all() and (s["n_with_percentile"] == 0).all()
    lines = headline.format_shares(s, small).splitlines()
    assert lines[1:] == ["expanding: 0 of 2 weeks have a percentile; no shares",
                         "rolling3: 0 of 2 weeks have a percentile; no shares"]


def test_main_prints_shares_from_validated_files(capsys):
    from .conftest import FIXTURE_DIR
    assert headline.main(["--raw-dir", str(FIXTURE_DIR)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("Unusual-flag shares for pct_oi_m_money_net (level)")
    assert out[1:] == ["expanding: 0 of 1 weeks have a percentile; no shares",
                       "rolling260: 0 of 1 weeks have a percentile; no shares"]


def test_main_validates_first(tmp_path, fixture_rows, capsys):
    from .conftest import write_csv
    header, fut, comb = fixture_rows
    r = list(fut)
    i = header.index("NonRept_Positions_Long_All")
    r[i] = str(int(r[i]) + 1)  # breaks the FutOnly identity: loader.load alone would accept it
    raw = tmp_path / "raw"
    raw.mkdir()
    write_csv(raw / "COTHist2011.csv", header, [r, comb])
    assert headline.main(["--raw-dir", str(raw)]) == 1
    err = capsys.readouterr()
    assert err.out == "" and err.err.startswith("FAILED:") and "identity" in err.err


def test_round_trip_with_flag_and_known_issue(small, tmp_path):
    small["known_issues"] = [{"id": "T1", "date": date(2011, 1, 25), "fields": ["m_money_long"],
                              "affects": ["pct_oi_*"], "note": "SYNTHETIC issue, with: punctuation (x)"}]
    head = headline.headline(table(small, LOW_TOO), small)
    assert head.iloc[0]["flag"] == "low" and head.iloc[0]["known_issue"].startswith("T1 (2011-01-25)")
    p = tmp_path / build.HEADLINE_NAME
    build._write(head, p)
    pd.testing.assert_frame_equal(build.read_headline(p, small), head)


# --- R4: no direction claim ---------------------------------------------------------

import re  # noqa: E402

NOTE = "not tested for prediction"
# Words that would state or imply a direction or a forecast. "long" and "short" alone cannot
# be listed: they are in measure and column names. The one allowed use is the headline's
# own note, in its prediction column only.
DIRECTION = re.compile(
    r"bull|bear|\bbuy|\bsell|neutral|direction|upside|downside|signal|predict|forecast|expect|tighten|loosen|"
    r"crowd|overbought|oversold|go long|go short|squeez|contrarian|rally|\brise|\brising|\bfall(ing|s)?\b|"
    r"risk[- ]?on|risk[- ]?off|bias|capitulat|revers|stretched|\bcover", re.I)
FLAG_VALUES = {"", "low", "high"}  # the only values a headline flag column may hold (A110)


def test_config_prediction_note(cfg):
    assert cfg["headline"]["prediction"] == NOTE


def test_headline_states_not_tested_in_its_own_column(small):
    row = headline.headline(table(small, LOW_TOO), small).iloc[0]
    assert "prediction" in headline.columns(small)
    assert row["prediction"] == NOTE
    assert headline.column_kinds(small)["prediction"] == "text"


def _direction_hits(path):
    """Column names and text values that match DIRECTION; the note is exempt only in
    positioning_headline.csv, column prediction."""
    d = pd.read_csv(path, dtype=str, keep_default_na=False)
    exempt = path.name == build.HEADLINE_NAME
    hits = [c for c in d.columns if DIRECTION.search(c) and not (exempt and c == "prediction")]
    for c in d.columns:
        for v in d[c].unique():
            if exempt and c == "prediction" and v == NOTE:
                continue
            if DIRECTION.search(v):
                hits.append((c, v))
    return hits


def _flag_values(path):
    d = pd.read_csv(path, dtype=str, keep_default_na=False)
    cols = [c for c in d.columns if c == "flag" or (c.startswith("flag_") and c != "flag_window")]
    assert len(cols) == 3, cols
    return {v for c in cols for v in d[c]}


def test_direction_pattern_catches_labels():
    for bad in ("bullish", "Bearish", "neutral", "buy", "sell signal", "expected to rise", "crowded long",
                "short squeeze risk", "contrarian long", "rally likely", "prices to rise", "prices fall",
                "risk-on", "risk off", "long bias", "capitulation", "short covering", "reversal", "stretched"):
        assert DIRECTION.search(bad), bad
    assert DIRECTION.search(NOTE)  # so the note really has to be exempted
    for fine in ("m_money_long", "m_money_short", "share_positive", "pct_oi_m_money_net", "unusual", "low", "high",
                 "below 0.1", "0.1 to 0.9", "above 0.9", "no percentile", "expanding", "rolling260",
                 "insufficient evidence", "primary", "sensitivity"):
        assert not DIRECTION.search(fine), fine


def test_exemption_is_only_the_headline_prediction_column(tmp_path):
    p = tmp_path / "positioning_analogs_summary.csv"
    pd.DataFrame({"note": [NOTE], "prediction": ["x"]}).to_csv(p, index=False)
    assert _direction_hits(p) == ["prediction", ("note", NOTE)]
    h = tmp_path / build.HEADLINE_NAME
    pd.DataFrame({"prediction": [NOTE], "flag": ["contrarian long"]}).to_csv(h, index=False)
    assert _direction_hits(h) == [("flag", "contrarian long")]


def test_no_positioning_output_carries_a_direction_label(tmp_path):
    from .test_build import run
    run(tmp_path / build.DEFAULT_OUTPUT.name)
    files = sorted(tmp_path.glob("positioning_*.csv"))
    assert len(files) == 8, files
    for f in files:
        assert _direction_hits(f) == [], f.name
    assert _flag_values(tmp_path / build.HEADLINE_NAME) <= FLAG_VALUES


def test_headline_flags_only_low_high_or_blank(small, tmp_path):
    p = tmp_path / build.HEADLINE_NAME
    t = table(small, LOW_TOO)
    for d in t["as_of_date"]:
        build._write(headline.headline(t, small, as_of=d), p)
        assert _flag_values(p) <= FLAG_VALUES, d
    h = headline.flag_history(t, small)
    assert set(h["flag_expanding"].dropna()) | set(h["flag_rolling3"].dropna()) == {"low", "high"}  # both occur
