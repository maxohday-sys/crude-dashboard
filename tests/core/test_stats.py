"""Phase 3 core: point-in-time percentile (mid-rank) and z-score vs prior values only."""
import math
import statistics

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core import stats


def at(res, i):
    # per column: a whole-row iloc would upcast to Float64 and turn NaN into <NA>
    return res["n_prior"].iloc[i], res["percentile"].iloc[i], res["zscore"].iloc[i]


def test_hand_worked_example():
    # prior 10, 20, 20, 30, 40; current 20 -> (1 below + 0.5 * 2 ties) / 5 = 0.4
    # mean 24, sample var 520 / 4 = 130, z = -4 / sqrt(130) = -0.350823...
    res = stats.prior_stats([10, 20, 20, 30, 40, 20], min_prior=5)
    n, p, z = at(res, 5)
    assert n == 5
    assert p == 0.4
    assert z == pytest.approx(-4 / math.sqrt(130), abs=1e-12)
    assert z == pytest.approx(-0.350823, abs=1e-6)
    assert res["percentile"].iloc[:5].isna().all() and res["zscore"].iloc[:5].isna().all()


def test_extremes():
    assert at(stats.prior_stats([10, 20, 20, 30, 40, 45], min_prior=5), 5)[1] == 1.0
    assert at(stats.prior_stats([10, 20, 20, 30, 40, 5], min_prior=5), 5)[1] == 0.0


def test_current_week_excluded():
    # including the current value would give (5 + 0.5) / 6 = 0.9167
    assert at(stats.prior_stats([1, 2, 3, 4, 5, 6], min_prior=5), 5)[1] == 1.0


def test_min_prior_boundary_default_156():
    res = stats.prior_stats(np.arange(158, dtype=float))
    assert pd.isna(res["percentile"].iloc[155]) and res["n_prior"].iloc[155] == 155
    assert res["n_prior"].iloc[156] == 156 and res["percentile"].iloc[156] == 1.0


def test_blanks_not_counted():
    v = [1.0, np.nan, 2.0, 3.0, np.nan, 4.0, 5.0, 6.0]
    res = stats.prior_stats(v, min_prior=5)
    assert list(res["n_prior"]) == [0, 1, 1, 2, 3, 3, 4, 5]
    assert pd.isna(res["percentile"].iloc[6])  # only 4 non-blank prior
    assert res["percentile"].iloc[7] == 1.0


def test_blank_current_gives_blank_result():
    res = stats.prior_stats([1, 2, 3, 4, 5, np.nan], min_prior=5)
    assert res["n_prior"].iloc[5] == 5
    assert pd.isna(res["percentile"].iloc[5]) and pd.isna(res["zscore"].iloc[5])


def test_rolling_needs_full_window():
    v = np.arange(262, dtype=float)
    res = stats.prior_stats(v, window=260)
    assert pd.isna(res["percentile"].iloc[259])
    assert res["n_prior"].iloc[260] == 260 and res["n_prior"].iloc[261] == 260
    assert res["percentile"].iloc[260] == 1.0


def test_rolling_window_drops_oldest():
    v = np.arange(262, dtype=float)
    w = v.copy()
    w[0] = 1e6  # only inside the window of row 260, not row 261
    a, b = stats.prior_stats(v, window=260), stats.prior_stats(w, window=260)
    assert a["percentile"].iloc[261] == b["percentile"].iloc[261]
    assert a["zscore"].iloc[261] == b["zscore"].iloc[261]
    assert a["percentile"].iloc[260] != b["percentile"].iloc[260]


def test_rolling_counts_non_blank_values():
    v = [1.0, 2.0, np.nan, 3.0, 4.0, 10.0]
    res = stats.prior_stats(v, window=3)
    assert pd.isna(res["percentile"].iloc[3])  # only 2 non-blank prior
    assert res["n_prior"].iloc[4] == 3  # 1, 2, 3 (blank skipped)
    assert res["n_prior"].iloc[5] == 3  # 2, 3, 4
    assert res["percentile"].iloc[5] == 1.0


def test_ties_survive_float_noise():
    noisy = 0.1 + 0.2  # 0.30000000000000004
    assert noisy != 0.3
    res = stats.prior_stats([0.1, 0.2, noisy, 0.4, 0.5, 0.3], min_prior=5)
    # rounded to 10 decimals: one tie -> (2 + 0.5) / 5; without rounding it would be 0.4
    assert res["percentile"].iloc[5] == 0.5


def test_constant_prior():
    res = stats.prior_stats([7, 7, 7, 7, 7, 7], min_prior=5)
    assert res["percentile"].iloc[5] == 0.5
    assert pd.isna(res["zscore"].iloc[5])


def test_constant_prior_with_float_noise_has_blank_z():
    res = stats.prior_stats([0.3, 0.1 + 0.2, 0.3, 0.1 + 0.2, 0.3, 0.3], min_prior=5)
    assert res["percentile"].iloc[5] == 0.5
    assert pd.isna(res["zscore"].iloc[5])


def test_large_integers_ordered_exactly():
    base = 3_000_000.0
    res = stats.prior_stats([base, base + 1, base + 2, base + 3, base + 4, base + 2], min_prior=5)
    assert res["percentile"].iloc[5] == 0.5  # 2 below, 1 tie


def brute(values, min_prior=None, window=None, decimals=10):
    out = []
    for t, x in enumerate(values):
        prior = [v for v in values[:t] if not math.isnan(v)]
        if window is not None:
            prior = prior[-window:]
        need = window if window is not None else min_prior
        if math.isnan(x) or len(prior) < need:
            out.append((len(prior), math.nan, math.nan))
            continue
        r, c = [round(v, decimals) for v in prior], round(x, decimals)
        p = (sum(v < c for v in r) + 0.5 * sum(v == c for v in r)) / len(prior)
        z = math.nan if len(set(r)) == 1 else (x - statistics.fmean(prior)) / statistics.stdev(prior)
        out.append((len(prior), p, z))
    return out


@pytest.mark.parametrize("kind", ["ints_with_ties", "floats"])
@pytest.mark.parametrize("window", [None, 30])
def test_matches_brute_force(kind, window):
    rng = np.random.default_rng(42)
    n = 200
    v = rng.integers(0, 15, n).astype(float) if kind == "ints_with_ties" else rng.normal(5, 3, n)
    v[rng.choice(n, 25, replace=False)] = np.nan
    v = list(v)
    res = stats.prior_stats(v, min_prior=10, window=window)
    ref = brute(v, min_prior=10, window=window)
    for i, (n_ref, p_ref, z_ref) in enumerate(ref):
        n_got, p_got, z_got = at(res, i)
        assert n_got == n_ref, i
        for got, want in ((p_got, p_ref), (z_got, z_ref)):
            assert (math.isnan(got) and math.isnan(want)) or abs(got - want) <= 1e-9, (i, got, want)


def test_no_look_ahead():
    rng = np.random.default_rng(7)
    v = rng.normal(0, 1, 120)
    full = stats.prior_stats(v, min_prior=10)
    changed = v.copy()
    changed[80:] = 1e9
    after = stats.prior_stats(changed, min_prior=10)
    pd.testing.assert_frame_equal(full.iloc[:80], after.iloc[:80])  # rows before the change
    assert after["n_prior"].iloc[80] == full["n_prior"].iloc[80]  # row 80 sees only 0..79
    for cut in (10, 50, 100):
        pd.testing.assert_frame_equal(stats.prior_stats(v[:cut], min_prior=10), full.iloc[:cut])


def test_accepts_nullable_int():
    s = pd.array([10, 20, 20, 30, 40, 20, pd.NA], dtype="Int64")
    res = stats.prior_stats(s, min_prior=5)
    assert res["percentile"].iloc[5] == 0.4 and pd.isna(res["percentile"].iloc[6])


def test_output_types_and_range():
    res = stats.prior_stats(np.random.default_rng(1).normal(0, 1, 50), min_prior=5)
    assert res["n_prior"].dtype == "Int64"
    assert res["percentile"].dtype == "float64" and res["zscore"].dtype == "float64"
    p = res["percentile"].dropna()
    assert ((p >= 0) & (p <= 1)).all()


def test_bad_arguments():
    with pytest.raises(ValueError):
        stats.prior_stats([1, 2, 3], min_prior=1)
    with pytest.raises(ValueError):
        stats.prior_stats([1, 2, 3], window=1)
