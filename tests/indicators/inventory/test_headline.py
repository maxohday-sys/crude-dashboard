"""Unit tests for the inventory headline (I2.4) and the direction-word scan, on SYNTHETIC tables.

The extremity and level rows here are made up in the shapes of A147-A149; no EIA number.
"""
import copy
import math

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import build, headline, loader, wordscan

REAL = loader.load_config()
H = REAL["headline"]
COLUMNS = ["name", "value", "percentile", "change_since_last_period", "flag", "source", "as_of_date",
           "available_from", "frequency", "status", "percentile_window", "percentile_expanding",
           "percentile_rolling", "n_prior_expanding", "n_prior_rolling", "flag_window", "flag_expanding",
           "flag_rolling", "baseline_years", "level", "known_issue", "scope", "evidence_status", "value_unit",
           "change_unit"]


def ext(dev=-1500.0, p_exp=0.25, p_rol=0.95, n_exp=2000, n_rol=260, change=300.0, level=400000.0,
        ki="", d="2026-11-13", years=5):
    """SYNTHETIC extremity rows for the headline series on one date (plus an older date)."""
    rows = []
    for date_, k in ((d, 0), ("2026-11-06", 1)):
        for measure, val in (("level", level - 10 * k), ("seasonal_dev", dev - k), ("change_1", change - k),
                             ("change_1_seasonal", 1.0)):
            for window, p, n in (("expanding", p_exp, n_exp), ("rolling", p_rol, n_rol)):
                rows.append({"series_id": "WCESTUS1", "data_date": date_, "measure": measure, "window": window,
                             "value": val, "percentile": p, "zscore": 0.5, "n_prior": n,
                             "seasonal_baseline": 1.0 if measure == "seasonal_dev" else math.nan,
                             "baseline_years": (years if measure == "seasonal_dev" else pd.NA),
                             "baseline_dates": "", "known_issue": ki})
    rows += [{**r, "series_id": "WCSSTUS1", "value": 999.0, "percentile": 0.5, "n_prior": 7, "known_issue": "decoy"}
             for r in list(rows)]                                   # a decoy series on the same dates
    return pd.DataFrame(rows)


def lev(d="2026-11-13", avail="2026-11-18"):
    return pd.DataFrame([{"series_id": "WCESTUS1", "data_date": "2026-11-06", "available_from": "2026-11-11"},
                         {"series_id": "WCESTUS1", "data_date": d, "available_from": avail}])


def test_columns_and_fields():
    h = headline.headline(ext(), lev(), REAL)
    assert list(h.columns) == COLUMNS and len(h) == 1
    r = h.iloc[0]
    assert (r["name"], r["source"], r["frequency"], r["status"]) == (H["name"], H["source"], "weekly", "ok")
    assert H["name"] == "inventory.us_crude_seasonal_dev"           # Max, A151
    assert r["value"] == -1500.0 and r["percentile"] == 0.95 and r["change_since_last_period"] == 300.0
    assert (r["as_of_date"], r["available_from"]) == ("2026-11-13", "2026-11-18")
    assert (r["percentile_expanding"], r["percentile_rolling"]) == (0.25, 0.95)
    assert (r["n_prior_expanding"], r["n_prior_rolling"], r["baseline_years"]) == (2000, 260, 5)
    assert r["percentile_window"] == "rolling" and r["flag_window"] == "rolling" and r["level"] == 400000.0
    assert (r["scope"], r["evidence_status"]) == ("US only", "not tested for prediction")
    assert r["change_unit"] == H["change_unit"] and r["value_unit"] == "thousand barrels"


@pytest.mark.parametrize("p, flag", [(0.90, "high"), (0.95, "high"), (0.10, "low"), (0.0, "low"),
                                     (0.5, ""), (0.8999, ""), (0.1001, "")])
def test_flag_bounds_inclusive(p, flag):
    r = headline.headline(ext(p_rol=p, p_exp=p), lev(), REAL).iloc[0]
    assert r["flag"] == flag and r["flag_rolling"] == flag and r["flag_expanding"] == flag


def test_flag_follows_the_rolling_window_only():
    r = headline.headline(ext(p_exp=0.05, p_rol=0.5), lev(), REAL).iloc[0]
    assert r["flag"] == "" and r["flag_expanding"] == "low" and r["flag_rolling"] == ""


def test_missing_deviation_is_data_missing():
    r = headline.headline(ext(dev=math.nan, p_exp=math.nan, p_rol=math.nan), lev(), REAL).iloc[0]
    assert r["status"] == "data missing" and pd.isna(r["value"]) and pd.isna(r["percentile"])
    assert r["flag"] == "" and r["change_since_last_period"] == 300.0


def test_headline_uses_the_latest_week_of_the_level_table():
    e = ext()
    lv = pd.concat([lev(), pd.DataFrame([{"series_id": "WCESTUS1", "data_date": "2026-11-20",
                                          "available_from": "2026-11-25"}])])
    with pytest.raises(DataError, match="2026-11-20"):        # the latest week has no extremity rows
        headline.headline(e, lv, REAL)


def test_known_issue_carried():
    assert headline.headline(ext(ki="lease_stocks (x)"), lev(), REAL).iloc[0]["known_issue"] == "lease_stocks (x)"


def test_config_checks():
    cfg = copy.deepcopy(REAL)
    cfg["headline"]["flag_low"], cfg["headline"]["flag_high"] = 0.9, 0.1
    with pytest.raises(DataError, match="flag"):
        headline.headline(ext(), lev(), cfg)
    cfg = copy.deepcopy(REAL)
    cfg["headline"]["series"] = "NOPE"
    with pytest.raises(DataError, match="NOPE"):
        headline.headline(ext(), lev(), cfg)
    cfg = copy.deepcopy(REAL)
    cfg["headline"]["percentile_window"] = "rolling260"
    with pytest.raises(DataError, match="window"):
        headline.headline(ext(), lev(), cfg)


# ---------------------------------------------------------------- word scan

def test_scan_passes_clean_text_and_exact_exempt_strings():
    wordscan.scan({"inventory_series.csv": pd.DataFrame({"reporting_note": ["26 of 27 members"]}),
                   "inventory_headline.csv": pd.DataFrame({"evidence_status": ["not tested for prediction"]})}, REAL)


@pytest.mark.parametrize("df", [
    pd.DataFrame({"note": ["stocks expected to fall"]}),
    pd.DataFrame({"signal": ["x"]}),
    pd.DataFrame({"evidence_status": ["not tested for prediction yet"]}),  # exempt only as the exact string
    pd.DataFrame({"coverage_note": ["x"]}),                                # Max: renamed, no longer exempt
    pd.DataFrame({"prediction": ["x"]}),
    pd.DataFrame({"flag": ["bullish"]}),
])
def test_scan_stops_on_a_direction_word(df):
    with pytest.raises(DataError, match="f.csv"):
        wordscan.scan({"f.csv": df}, REAL)


def test_build_scans_before_writing(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise DataError("SYNTHETIC scan hit")
    monkeypatch.setattr(build.wordscan, "scan", boom)
    with pytest.raises(DataError):
        build.write_all({"inventory_headline.csv": ext()}, tmp_path, REAL)
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- I2.4 reviewer round 1

A111 = (r"bull|bear|\bbuy|\bsell|neutral|direction|upside|downside|signal|predict|forecast|expect|tighten|loosen|"
        r"crowd|overbought|oversold|go long|go short|squeez|contrarian|rally|\brise|\brising|\bfall(ing|s)?\b|"
        r"risk[- ]?on|risk[- ]?off|bias|capitulat|revers|stretched|\bcover")


def test_pattern_is_a111_list():
    assert REAL["wordscan"]["pattern"] == A111


def test_exempt_list_is_exactly_this():
    assert REAL["wordscan"]["exempt"] == [
        {"file": "inventory_headline.csv", "column": "evidence_status", "value": "not tested for prediction"},
    ]                                                   # Max, 23 Nov 2026: the spec's list only (A150)


@pytest.mark.parametrize("bad", ["bullish", "Bearish", "neutral", "buy", "sell signal", "expected to rise",
                                 "crowded long", "short squeeze risk", "contrarian long", "rally likely",
                                 "prices fall", "risk-on", "risk off", "long bias", "capitulation",
                                 "short covering", "reversal", "stretched", "SIGNAL", "Forecast", "RALLY"])
def test_every_a111_word_is_caught_in_any_case(bad):
    with pytest.raises(DataError):
        wordscan.scan({"inventory_levels.csv": pd.DataFrame({"known_issue": [bad]})}, REAL)


def test_hit_in_the_last_file_or_the_headline_is_caught():
    clean = pd.DataFrame({"x": ["fine"]})
    with pytest.raises(DataError, match="inventory_extremity.csv"):
        wordscan.scan({"inventory_series.csv": clean, "inventory_levels.csv": clean,
                       "inventory_extremity.csv": pd.DataFrame({"x": ["signal"]})}, REAL)
    with pytest.raises(DataError, match="inventory_headline.csv"):
        wordscan.scan({"inventory_series.csv": clean,
                       "inventory_headline.csv": pd.DataFrame({"name": ["upside"]})}, REAL)


@pytest.mark.parametrize("files", [
    {"inventory_headline.csv": pd.DataFrame({"note": ["not tested for prediction"]})},        # other column
    {"inventory_levels.csv": pd.DataFrame({"evidence_status": ["not tested for prediction"]})},  # other file
    {"inventory_series.csv": pd.DataFrame({"coverage_note": ["x"]})},                          # renamed (Max)
    {"inventory_headline.csv": pd.DataFrame({"prediction": ["not tested for prediction"]})},   # renamed (Max)
])
def test_exemptions_only_in_their_file_and_column(files):
    with pytest.raises(DataError):
        wordscan.scan(files, REAL)


def test_baseline_years_read_from_the_row():
    assert headline.headline(ext(years=4), lev(), REAL).iloc[0]["baseline_years"] == 4


def test_known_issue_joins_the_change_row_labels():
    e = ext()
    m = (e["series_id"] == "WCESTUS1") & (e["data_date"] == "2026-11-13")
    e.loc[m & (e["measure"] == "seasonal_dev"), "known_issue"] = "lease_stocks (a) | totals_2016 (c)"
    e.loc[m & (e["measure"] == "change_1"), "known_issue"] = "lease_stocks (a) | propylene_terminals (b)"
    assert headline.headline(e, lev(), REAL).iloc[0]["known_issue"] == \
        "lease_stocks (a) | totals_2016 (c) | propylene_terminals (b)"


def test_exempt_entry_needs_file_column_and_value():
    import copy
    cfg = copy.deepcopy(REAL)
    cfg["wordscan"]["exempt"] = [{"file": "inventory_headline.csv", "column": "evidence_status"}]
    with pytest.raises(DataError, match="exempt"):
        wordscan.scan({"inventory_levels.csv": pd.DataFrame({"x": ["fine"]})}, cfg)
