"""One-off A15 sensitivity: swap spread percentiles recomputed without the outlier."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core import stats
from crude_dashboard.indicators.positioning import levels, percentiles

from .test_levels import make_futonly, tuesdays

COLUMNS = ["variant", "measure", "horizon", "window", "n_compared", "n_over_threshold",
           "max_abs_change", "date_of_max", "n_band_crossings"]
VARIANTS = ["level_drop_2021-01-12", "level_drop_2021-01-12_to_2021-01-26",
            "changes_drop_spanning_2021-01-12"]


@pytest.fixture
def small_cfg(cfg):
    cfg["percentiles"]["min_prior"] = 5
    cfg["percentiles"]["rolling_window"] = 8
    return cfg


def stepped_table(cfg):
    """10 quiet weeks, then a stepped jump from 2021-01-12 (like the real series)."""
    ds = tuesdays(date(2020, 11, 3), 40)
    rng = np.random.default_rng(3)
    level = {date(2021, 1, 12): 1000, date(2021, 1, 19): 1200, date(2021, 1, 26): 1100}
    rows = []
    for d in ds:
        v = level.get(d, 500 if d > date(2021, 1, 26) else 100 + int(rng.integers(0, 10)))
        rows.append({"swap_spread": v, "open_interest": 10_000 + v})
    return levels.build_table(make_futonly(ds, rows), cfg)


def test_config(cfg):
    s = cfg["percentiles"]["a15_sensitivity"]
    assert s["measures"] == ["swap_spread"]
    assert s["level_drops"] == [[date(2021, 1, 12), date(2021, 1, 12)],
                                [date(2021, 1, 12), date(2021, 1, 26)]]
    assert s["threshold"] == 0.05
    assert s["bands"] == [0.1, 0.9]


def test_structure(small_cfg):
    res = percentiles.a15_sensitivity(stepped_table(small_cfg), small_cfg)
    assert list(res.columns) == COLUMNS
    assert list(dict.fromkeys(res["variant"])) == VARIANTS
    lv = res[res["variant"].str.startswith("level")]
    ch = res[res["variant"].str.startswith("changes")]
    assert set(lv["horizon"]) == {0} and set(ch["horizon"]) == set(levels.HORIZONS)
    assert len(res) == 2 * 2 + len(levels.HORIZONS) * 2


def test_level_drop_matches_manual_recompute(small_cfg):
    t = stepped_table(small_cfg)
    res = percentiles.a15_sensitivity(t, small_cfg).set_index(["variant", "horizon", "window"])
    base = stats.prior_stats(t["swap_spread"], min_prior=5)["percentile"]
    dropped = t["swap_spread"].copy()
    dropped[t["as_of_date"] == date(2021, 1, 12)] = pd.NA
    alt = stats.prior_stats(dropped, min_prior=5)["percentile"]
    keep = (t["as_of_date"] != date(2021, 1, 12)) & base.notna() & alt.notna()
    diff = (alt[keep] - base[keep]).abs()
    r = res.loc[("level_drop_2021-01-12", 0, "expanding")]
    assert r["n_compared"] == keep.sum()
    assert r["max_abs_change"] == pytest.approx(diff.max())
    assert r["n_over_threshold"] == (diff > 0.05).sum()
    assert r["n_over_threshold"] >= 1  # the planted step is detected


@pytest.mark.parametrize("k", [1, 4])
def test_changes_drop_only_spanning_windows(small_cfg, k):
    t = stepped_table(small_cfg)
    res = percentiles.a15_sensitivity(t, small_cfg).set_index(["variant", "horizon", "window"])
    jump = date(2021, 1, 12)
    spans = pd.Series([b is not None and b < jump <= d
                       for b, d in zip(t[f"base_date_{k}w"], t["as_of_date"])])
    assert spans.sum() == k  # the k-week changes ending 2021-01-12 .. k-1 weeks later
    s = t[f"chg_{k}w_swap_spread"]
    dropped = s.copy()
    dropped[spans] = pd.NA
    base = stats.prior_stats(s, min_prior=5)["percentile"]
    alt = stats.prior_stats(dropped, min_prior=5)["percentile"]
    keep = ~spans & base.notna() & alt.notna()
    r = res.loc[("changes_drop_spanning_2021-01-12", k, "expanding")]
    assert r["n_compared"] == keep.sum()
    assert r["max_abs_change"] == pytest.approx((alt[keep] - base[keep]).abs().max())


def test_band_crossings_counted(small_cfg):
    res = percentiles.a15_sensitivity(stepped_table(small_cfg), small_cfg)
    assert (res["n_band_crossings"] >= 0).all()
    assert res["n_band_crossings"].dtype == "int64"


def test_format_report_mentions_steps(small_cfg):
    res = percentiles.a15_sensitivity(stepped_table(small_cfg), small_cfg)
    text = percentiles.format_sensitivity(res)
    assert "level_drop_2021-01-12_to_2021-01-26" in text
    assert "stepped" in text
