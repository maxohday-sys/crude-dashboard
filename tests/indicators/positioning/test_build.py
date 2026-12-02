"""Full-history tables in data/processed/: one command, deterministic, validated first.

Tests pass a small in-memory price table (no .xls fixture exists; xlrd cannot write
one); the default build reads data/raw/price/rbrted.xls and is tested when present.
"""
from datetime import date

import pandas as pd
import pytest

from crude_dashboard.core import paths
from crude_dashboard.indicators.positioning import build, levels, loader, outcomes, percentiles
from crude_dashboard.indicators.positioning.loader import DataError

from .conftest import FIXTURE_DIR, write_csv

# fixture week: as-of Tue 2011-09-06, available_from Mon 2011-09-12
PRICES = pd.DataFrame({"date": [date(2011, 9, 6), date(2011, 9, 12)],
                       "price": pd.Series([115.5, 112.25], dtype="float64")})
PHASE4 = (build.PRICE_WEEKLY_NAME, build.PRICE_SUMMARY_NAME, build.PRICE_BUCKETS_NAME)


def run(out, **kw):
    return build.run(FIXTURE_DIR, out, prices=PRICES, **kw)


def test_default_output_path():
    assert build.DEFAULT_OUTPUT == paths.PROCESSED_DIR / "positioning_futonly_weekly.csv"


def test_run_writes_table(tmp_path):
    out = run(tmp_path / "t.csv")
    assert out == tmp_path / "t.csv"
    expected = levels.build_table(loader.load(FIXTURE_DIR).futonly, loader.load_config())
    assert list(pd.read_csv(out).columns) == list(expected.columns)
    assert len(pd.read_csv(out)) == 1


def test_deterministic(tmp_path):
    a = run(tmp_path / "a.csv").read_bytes()
    b = run(tmp_path / "b.csv").read_bytes()
    assert a == b


def test_blanks_written_as_empty(tmp_path):
    text = run(tmp_path / "t.csv").read_text()
    for token in ("nan", "NaN", "<NA>", "NaT", "None"):
        assert token not in text, token


def test_round_trip_keeps_types(tmp_path):
    out = run(tmp_path / "t.csv")
    expected = levels.build_table(loader.load(FIXTURE_DIR).futonly, loader.load_config())
    pd.testing.assert_frame_equal(build.read_table(out), expected)


def test_validation_runs_first(tmp_path, fixture_rows):
    header, fut, comb = fixture_rows
    r = list(fut)
    i = header.index("NonRept_Positions_Long_All")
    r[i] = str(int(r[i]) + 1)  # breaks the FutOnly identity
    raw = tmp_path / "raw"
    raw.mkdir()
    write_csv(raw / "COTHist2011.csv", header, [r, comb])
    with pytest.raises(DataError, match="identity"):
        build.run(raw, tmp_path / "t.csv", prices=PRICES)
    assert not (tmp_path / "t.csv").exists()


def test_percentiles_file_written_next_to_table(tmp_path):
    run(tmp_path / "t.csv")
    p = tmp_path / build.PERCENTILES_NAME
    assert build.PERCENTILES_NAME == "positioning_futonly_percentiles.csv"
    assert p.is_file()
    text = p.read_text()
    for token in ("nan", "NaN", "<NA>", "NaT", "None"):
        assert token not in text, token


def test_percentiles_round_trip_and_deterministic(tmp_path):
    run(tmp_path / "a.csv", percentiles_out=tmp_path / "pa.csv")
    run(tmp_path / "b.csv", percentiles_out=tmp_path / "pb.csv")
    assert (tmp_path / "pa.csv").read_bytes() == (tmp_path / "pb.csv").read_bytes()
    cfg = loader.load_config()
    table = levels.build_table(loader.load(FIXTURE_DIR).futonly, cfg)
    expected = percentiles.compute_percentiles(table, cfg)
    pd.testing.assert_frame_equal(build.read_percentiles(tmp_path / "pa.csv"), expected)


def test_phase4_file_names():
    assert PHASE4 == ("positioning_price_weekly.csv", "positioning_price_summary.csv",
                      "positioning_price_buckets.csv")


def test_phase4_files_written_next_to_table(tmp_path):
    run(tmp_path / "t.csv")
    for name in PHASE4:
        text = (tmp_path / name).read_text()
        for token in ("nan", "NaN", "<NA>", "NaT", "None"):
            assert token not in text, (name, token)


def test_phase4_deterministic(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    run(tmp_path / "a" / "t.csv")
    run(tmp_path / "b" / "t.csv")
    for name in PHASE4:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


def test_phase4_round_trip_keeps_types(tmp_path):
    run(tmp_path / "t.csv")
    cfg = loader.load_config()
    table = levels.build_table(loader.load(FIXTURE_DIR).futonly, cfg)
    weekly, summary, buckets = outcomes.compute(table, PRICES, cfg)
    got = build.read_price_weekly(tmp_path / build.PRICE_WEEKLY_NAME)
    pd.testing.assert_frame_equal(got, weekly)
    assert got["entry_date"].iloc[0] == date(2011, 9, 12) and got["price_asof"].iloc[0] == 115.5
    assert str(got["entry_gap_days"].dtype) == "Int64"
    pd.testing.assert_frame_equal(build.read_price_summary(tmp_path / build.PRICE_SUMMARY_NAME), summary)
    pd.testing.assert_frame_equal(build.read_price_buckets(tmp_path / build.PRICE_BUCKETS_NAME), buckets)


def test_missing_price_file_writes_nothing(tmp_path):
    with pytest.raises(DataError, match="price file not found"):
        build.run(FIXTURE_DIR, tmp_path / "t.csv", price_file=tmp_path / "rbrted.xls")
    assert list(tmp_path.iterdir()) == []


PHASE5 = (build.ANALOGS_SUMMARY_NAME, build.ANALOGS_EPISODES_NAME)


def test_phase5_file_names():
    assert PHASE5 == ("positioning_analogs_summary.csv", "positioning_analogs_episodes.csv")


def test_phase5_files_written_and_deterministic(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    run(tmp_path / "a" / "t.csv")
    run(tmp_path / "b" / "t.csv")
    for name in PHASE5:
        text = (tmp_path / "a" / name).read_text()
        for token in ("nan", "NaN", "<NA>", "NaT", "None"):
            assert token not in text, (name, token)
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


def test_phase5_round_trip_keeps_types(tmp_path):
    from crude_dashboard.indicators.positioning import analogs
    run(tmp_path / "t.csv")
    cfg = loader.load_config()
    table = levels.build_table(loader.load(FIXTURE_DIR).futonly, cfg)
    summary, episodes = analogs.latest(table, PRICES, cfg)
    assert (summary["status"] == "data missing").all()  # one fixture week: no percentile
    pd.testing.assert_frame_equal(build.read_analogs_summary(tmp_path / build.ANALOGS_SUMMARY_NAME), summary)
    pd.testing.assert_frame_equal(build.read_analogs_episodes(tmp_path / build.ANALOGS_EPISODES_NAME), episodes)
