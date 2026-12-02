"""P4.3 evaluation engine (A95, A96) on SYNTHETIC series only (random numbers with a known
planted effect, or none). No market data."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import evaluation as ev

H = 20
KW = dict(draws=500, seed=7, k=1, alpha=0.05, family=7, min_nonoverlap=8)


def overlapping(noise: np.ndarray, h: int) -> np.ndarray:
    """SYNTHETIC forward values: h-day sums of daily noise (overlapping windows)."""
    c = np.concatenate([[0.0], np.cumsum(noise)])
    return c[h:h + len(noise) - h + 1] - c[:len(noise) - h + 1]


def sample(beta=0.0, n=2000, seed=0, h=H, beta_second=None, kind="continuous"):
    """SYNTHETIC: a slowly moving signal and h-day forward values with a planted effect."""
    rng = np.random.default_rng(seed)
    x = pd.Series(rng.normal(size=n + h)).rolling(h, min_periods=1).mean().to_numpy()[:n]
    noise = overlapping(rng.normal(size=n + h), h)[:n]
    b = np.full(n, beta)
    if beta_second is not None:
        b[n // 2:] = beta_second
    days = [date(2000, 1, 3) + timedelta(i) for i in range(n)]
    if kind == "continuous":
        fwd = b * x * np.sqrt(h) * 4 + noise
        pos = np.sign(x)
        return pd.DataFrame({"date": days, "pos": range(n), "value": x, "fwd": fwd, "position": pos})
    side = np.where(x > 0.25, 1, np.where(x < -0.25, -1, 0))
    fwd = b * side * np.sqrt(h) + noise
    return pd.DataFrame({"date": days, "pos": range(n), "value": side, "fwd": fwd, "position": side})


def run(s, kind="continuous", sign=1, net=None, excluded=None, **kw):
    excluded = pd.Series(False, index=s.index) if excluded is None else excluded
    net = (s["position"] * s["fwd"]).where(s["position"] != 0) if net is None else net
    return ev.evaluate(kind, s, H, sign, excluded, net, **{**KW, **kw})


def test_spearman_known_values_and_ties():
    assert ev.spearman([1, 2, 3, 4], [1, 3, 2, 4]) == pytest.approx(0.8)
    assert ev.spearman([1, 1, 2, 3], [1, 2, 3, 4]) == pytest.approx(np.corrcoef([1.5, 1.5, 3, 4], [1, 2, 3, 4])[0, 1])
    assert np.isnan(ev.spearman([1, 1, 1], [1, 2, 3]))


def test_nonoverlap_greedy():
    assert ev.nonoverlap(range(40), 20) == 2
    assert ev.nonoverlap(range(41), 20) == 3
    assert ev.nonoverlap([0, 5, 20, 21, 45], 20) == 3
    assert ev.nonoverlap([], 20) == 0


def test_blocks_and_permutation_keep_blocks_whole():
    b = ev.blocks(45, 20)
    assert [len(x) for x in b] == [20, 20, 5]
    v = np.arange(45)
    p = ev.block_permute(v, 20, np.random.default_rng(3))
    assert sorted(p) == list(v)
    starts = [p[i] for i in range(len(p)) if i == 0 or p[i] != p[i - 1] + 1]
    assert sorted(starts) == [0, 20, 40]


def test_shuffle_reproducible_and_matches_recomputed_spearman():
    s = sample(0.0, n=300)
    a = ev.shuffle_stats("continuous", s["value"], s["fwd"], H, 5, 11, 2)
    assert np.array_equal(a, ev.shuffle_stats("continuous", s["value"], s["fwd"], H, 5, 11, 2))
    assert not np.array_equal(a, ev.shuffle_stats("continuous", s["value"], s["fwd"], H, 5, 11, 3))
    rng = np.random.default_rng([11, 2])
    b = ev.blocks(len(s), H)
    for d in range(5):
        idx = np.concatenate([b[i] for i in rng.permutation(len(b))])
        assert a[d] == pytest.approx(ev.spearman(s["value"].to_numpy()[idx], s["fwd"]), abs=1e-12)


def test_threshold_is_the_family_quantile_of_absolute_values():
    x = np.linspace(-1, 1, 1001)
    assert ev.threshold(x, 0.05, 7) == pytest.approx(np.quantile(np.abs(x), 1 - 0.05 / 7))


def test_newey_west_matches_bartlett_formula():
    y = np.random.default_rng(5).normal(size=200).cumsum() % 3
    L, n = 4, 200
    e = y - y.mean()
    g = [e[l:] @ e[:n - l] / n for l in range(L + 1)]
    var = (g[0] + 2 * sum((1 - l / (L + 1)) * g[l] for l in range(1, L + 1))) / n
    assert ev.newey_west_se(y, L + 1) == pytest.approx(np.sqrt(var), rel=1e-9)


def test_planted_continuous_effect_is_supported():
    r = run(sample(0.5))
    assert r["verdict"] == ev.SUPPORTED, r
    assert all(r["direction_ok"].values()) and r["larger_than_shuffled"]
    assert r["full"]["n_nonoverlap"] == 100 and r["split_date"] == date(2000, 1, 3) + timedelta(1000)


def test_noise_rarely_passes():
    """Pure noise: the threshold is set for 0.05 / 7 two-sided, so passes should be rare."""
    passes = sum(run(sample(0.0, seed=s), seed=s)["verdict"] == ev.SUPPORTED for s in range(40))
    assert passes <= 1


def test_effect_in_one_half_only_fails_the_halves_rule():
    r = run(sample(0.6, beta_second=-0.6))
    assert r["direction_ok"]["second"] is False and r["verdict"] != ev.SUPPORTED


def test_strong_opposite_effect_is_labelled_opposite():
    r = run(sample(-0.5))
    assert r["verdict"] == ev.OPPOSITE


def test_predicted_negative_sign():
    r = run(sample(-0.5), sign=-1, net=None)
    assert r["full"]["statistic"] > 0  # signed so that > 0 is the predicted direction


def test_negative_net_fails():
    s = sample(0.5)
    net = (s["position"] * s["fwd"] - 1e6).where(s["position"] != 0)
    assert run(s, net=net)["verdict"] == ev.NOT_SUPPORTED


def test_too_few_nonoverlapping_is_insufficient():
    r = run(sample(0.5, n=300))  # 150 per half: 8 non-overlapping 20-day windows each
    assert r["first"]["n_nonoverlap"] == 8 and r["verdict"] != ev.INSUFFICIENT
    r = run(sample(0.5, n=290))
    assert r["first"]["n_nonoverlap"] == 8 and r["second"]["n_nonoverlap"] == 8
    r = run(sample(0.5, n=280))
    assert r["first"]["n_nonoverlap"] == 7 and r["verdict"] == ev.INSUFFICIENT


def test_excluded_window_is_its_own_part():
    s = sample(0.5)
    excl = pd.Series(np.arange(len(s)) < 1000)
    r = run(s, excluded=excl)
    assert r["excluded"]["n"] == 1000
    assert r["excluded"]["statistic"] == pytest.approx(
        ev.spearman(s["value"][1000:], s["fwd"][1000:]))


def test_planted_event_effect_is_supported_and_noise_is_not():
    r = run(sample(0.5, kind="event"), kind="event")
    assert r["verdict"] == ev.SUPPORTED, r
    assert r["full"]["n_nonoverlap"] <= ev.nonoverlap(range(2000), H)
    r0 = run(sample(0.0, kind="event", seed=3), kind="event")
    assert r0["verdict"] != ev.SUPPORTED


def test_hit_rate_counts_positions_only():
    assert ev.hit_rate([1, -1, 0, 1], [2.0, 1.0, 5.0, 0.0]) == pytest.approx(1 / 3)


def test_blank_or_unsorted_sample_stops():
    s = sample(0.5, n=300)
    s.loc[5, "fwd"] = np.nan
    with pytest.raises(DataError, match="blank"):
        run(s)
    with pytest.raises(DataError, match="date order"):
        run(sample(0.5, n=300).iloc[::-1])


def test_event_shuffle_permutes_positions_with_side_zero_days():
    s = sample(0.5, n=300, kind="event")
    a = ev.shuffle_stats("event", s["position"], s["fwd"], H, 4, 11, 4)
    rng = np.random.default_rng([11, 4])
    b = ev.blocks(len(s), H)
    for d in range(4):
        idx = np.concatenate([b[i] for i in rng.permutation(len(b))])
        assert a[d] == pytest.approx(ev.event_mean(s["position"].to_numpy()[idx], s["fwd"]), abs=1e-12)
    assert (s["position"] == 0).any()  # side-0 days are in the sample, so blocks are h days


def test_insufficient_takes_precedence_over_opposite():
    r = run(sample(-0.8, n=280))
    assert r["first"]["n_nonoverlap"] == 7 and r["verdict"] == ev.INSUFFICIENT


def test_threshold_uses_the_seeded_shuffle_and_is_reproducible():
    s = sample(0.5)
    assert run(s)["threshold"] == run(s)["threshold"]
    assert run(s)["threshold"] != run(s, k=2)["threshold"]


# --- round 2: per-side means, the excluded window, stops, stricter checks ------------

def test_mean_by_event_side():
    s = pd.DataFrame({"date": [date(2001, 1, i) for i in range(1, 7)], "pos": range(6),
                      "value": [1, 1, -1, 0, -1, 1], "fwd": [2.0, 4.0, -3.0, 9.0, 1.0, 0.0],
                      "position": [-1, -1, 1, 0, 1, -1]})
    p = ev.part_summary("event", s, 1, -1)
    assert (p["mean_high_side"], p["n_high_side"]) == (pytest.approx(2.0), 3)
    assert (p["mean_low_side"], p["n_low_side"]) == (pytest.approx(-1.0), 2)
    assert p["statistic"] == pytest.approx((-2 - 4 - 3 + 1 - 0) / 5)


def test_excluded_window_boundaries():
    d = [date(2020, 2, 3), date(2020, 2, 4), date(2020, 6, 30), date(2020, 7, 1)]
    x = [date(2020, 2, 28), date(2020, 3, 2), date(2020, 7, 29), date(2020, 7, 30)]
    assert ev.excluded(d, x, date(2020, 3, 1), date(2020, 6, 30)).tolist() == [False, True, True, False]


@pytest.mark.parametrize("col, bad, msg", [("position", np.nan, "blank position"), ("position", 2, "position")])
def test_bad_positions_stop(col, bad, msg):
    s = sample(0.5, n=300)
    s.loc[5, col] = bad
    with pytest.raises(DataError, match=msg):
        run(s)


def test_blank_net_on_a_held_day_and_length_mismatch_stop():
    s = sample(0.5, n=300)
    net = (s["position"] * s["fwd"]).where(s["position"] != 0)
    net.iloc[int(np.flatnonzero(s["position"] != 0)[0])] = np.nan
    with pytest.raises(DataError, match="blank net"):
        run(s, net=net)
    with pytest.raises(DataError, match="length"):
        run(s, net=(s["position"] * s["fwd"])[:-1])
    with pytest.raises(DataError, match="length"):
        run(s, excluded=pd.Series(False, index=range(len(s) - 1)))


def test_evaluate_threshold_is_its_own_family_quantile():
    s = sample(0.5)
    r = run(s)
    sh = ev.shuffle_stats("continuous", s["value"], s["fwd"], H, KW["draws"], KW["seed"], KW["k"])
    assert r["threshold"] == pytest.approx(np.quantile(np.abs(sh), 1 - 0.05 / 7), abs=1e-15)


def test_strictly_above_the_threshold(monkeypatch):
    s = sample(0.5)
    r = run(s)
    stat = r["full"]["statistic"]
    monkeypatch.setattr(ev, "threshold", lambda *a, **k: stat)  # equal is not above
    r2 = run(s)
    assert r2["larger_than_shuffled"] is False and r2["verdict"] == ev.NOT_SUPPORTED


def test_wrong_sign_only_in_the_excluded_part_fails():
    s = sample(0.5)
    excl = pd.Series(np.arange(len(s)) >= 300)  # the "without" part is the first 300 days only
    s.loc[:299, "fwd"] = -s.loc[:299, "fwd"]
    r = run(s, excluded=excl)
    assert r["direction_ok"]["excluded"] is False and r["verdict"] != ev.SUPPORTED


def test_weak_opposite_effect_is_not_supported_not_opposite():
    r = run(sample(-0.2))  # seed 0: statistic -0.02, threshold about 0.19
    assert r["full"]["statistic"] < 0 and not r["larger_than_shuffled"] and r["verdict"] == ev.NOT_SUPPORTED


def test_only_the_second_half_short_is_insufficient():
    s = sample(0.5, n=300)
    s["pos"] = list(range(150)) + [150 + i // 20 for i in range(150)]  # second half packed into 8 trading days
    r = run(s)
    assert r["first"]["n_nonoverlap"] >= 8 and r["second"]["n_nonoverlap"] < 8 and r["verdict"] == ev.INSUFFICIENT


def test_event_half_reversal_and_negative_prediction():
    s = sample(0.6, beta_second=-0.6, kind="event")
    r = run(s, kind="event")
    assert r["direction_ok"]["second"] is False and r["verdict"] != ev.SUPPORTED
    s = sample(-1.0, kind="event")
    s["position"] = -s["value"]  # predicted sign -1: position = -side
    r = run(s, kind="event", sign=-1)
    assert r["full"]["statistic"] > 0 and r["verdict"] == ev.SUPPORTED


def test_nonoverlap_of_held_positions_reported():
    s = sample(0.5)
    s.loc[:999, "position"] = 0  # no position in the first half (as before the expanding percentile)
    r = run(s)
    assert r["full"]["n_nonoverlap_positions"] == ev.nonoverlap(range(1000, 2000), H) == 50
    assert r["full"]["n_nonoverlap"] == 100


def test_excluded_stops_on_length_blank_exit_and_mixed_date_types():
    d = [date(2020, 2, 3), date(2020, 2, 4)]
    x = [date(2020, 2, 28), date(2020, 3, 2)]
    a, b = date(2020, 3, 1), date(2020, 6, 30)
    with pytest.raises(DataError, match="differ in length"):
        ev.excluded(d, x[:1], a, b)
    with pytest.raises(DataError, match="blank exit date"):
        ev.excluded(d, [x[0], None], a, b)
    with pytest.raises(DataError, match="blank exit date"):
        ev.excluded(d, [x[0], pd.NaT], a, b)
    with pytest.raises(DataError, match="date types"):
        ev.excluded([pd.Timestamp(v) for v in d], x, a, b)
