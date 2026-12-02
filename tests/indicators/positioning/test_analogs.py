"""Phase 5: analog episodes, on hand-made data.

Worked example (approved 2026-10-28). Week i has its as-of Tuesday at
2010-01-05 + 7i and available_from on the Monday after (+6 days). Today is week
100 with level percentile 0.62 and 13-week-change percentile 0.30, so a past week
matches when level is in [0.52, 0.72] and change in [0.20, 0.40] (bounds included).

  week  level  change  match          episode
  10    0.55   0.25    yes            E1 starts (no earlier match)
  11    0.58   0.33    yes            E1 (1 week after 10)
  12    0.75   0.30    no (level)
  14    0.60   0.21    yes            E1 (3 weeks after 11)
  19    0.70   0.40    yes (edge)     E2 starts (5 weeks after 14)
  23    0.52   0.38    yes (edge)     E2 (4 weeks: not more than 4)
  40    0.65   0.19    no (change)
  60    0.62   0.31    yes            E3
  80    0.66   0.29    yes            E4
  90    0.64   0.35    yes            E5
  97    0.61   0.30    yes            E6 (7 weeks after 90)
  99    0.60   0.28    yes            E6

10 matching weeks, 6 episodes. Eligibility for horizon k depends on dates only:
the scheduled exit Monday (available_from + 7k, i.e. Monday of week w+k+1), plus
the 4-day entry cap, plus 7 days for the unknown price lag, must be on or before
today's as-of date. That is Friday of week w+k+2 <= Tuesday of week 100, so
w <= 97 - k:
  4w  (w <= 93): E1-E5 (10, 19, 60, 80, 90)  n 5  non-overlapping 5
  13w (w <= 84): E1-E4 (10, 19, 60, 80)      n 4  non-overlapping 3 (19 is < 13 weeks after 10)
  26w (w <= 71): E1-E3 (10, 19, 60)          n 3  non-overlapping 2
All below 8, so every horizon is "insufficient evidence".
"""
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.indicators.positioning import analogs, outcomes

D = date
START = D(2010, 1, 5)  # a Tuesday


def tue(i):
    return START + timedelta(days=7 * i)


def mon(i):  # Monday after week i's as-of date = available_from of week i
    return tue(i) + timedelta(days=6)


MATCHES = {10: (0.55, 0.25), 11: (0.58, 0.33), 12: (0.75, 0.30), 14: (0.60, 0.21),
           19: (0.70, 0.40), 23: (0.52, 0.38), 40: (0.65, 0.19), 60: (0.62, 0.31),
           80: (0.66, 0.29), 90: (0.64, 0.35), 97: (0.61, 0.30), 99: (0.60, 0.28),
           100: (0.62, 0.30)}
TODAY = 100


def example_weeks(n_weeks=TODAY + 30, issue_weeks=()):
    """Weeks 0..n_weeks-1 with hand-set percentiles; non-listed weeks never match."""
    level, change = [], []
    for i in range(n_weeks):
        lv, ch = MATCHES.get(i, (0.05, 0.95))
        level.append(lv)
        change.append(ch)
    level[5] = math.nan  # blank weeks are never candidates
    change[6] = math.nan
    weeks = pd.DataFrame({
        "as_of_date": [tue(i) for i in range(n_weeks)],
        "available_from": [mon(i) for i in range(n_weeks)],
        "known_issue": [("A15 (2021-01-12): test label; affects pct_oi_*" if i in issue_weeks else None)
                        for i in range(n_weeks)],
    })
    return weeks, np.array(level), np.array(change)


def daily_prices(first, last, drop=()):
    """Every weekday from first to last; price = 50 + 0.1 * days since START."""
    out, d = [], first
    while d <= last:
        if d.weekday() < 5 and d not in drop:
            out.append((d, 50 + 0.1 * (d - START).days))
        d += timedelta(days=1)
    return pd.DataFrame({"date": [x for x, _ in out], "price": pd.Series([p for _, p in out], dtype="float64")})


def px(d):
    return 50 + 0.1 * (d - START).days


@pytest.fixture
def cfg(cfg):
    return cfg


def run_example(cfg, as_of=None, drop=(), issue_weeks=(), truncate=False):
    weeks, lv, ch = example_weeks(issue_weeks=issue_weeks)
    prices = daily_prices(START, tue(TODAY + 30), drop)
    as_of = as_of or tue(TODAY)
    if truncate:  # only what was public at as_of: COT rows to as_of, prices to as_of - 7 days
        keep = (weeks["as_of_date"] <= as_of).to_numpy()
        weeks, lv, ch = weeks[keep].reset_index(drop=True), lv[keep], ch[keep]
        prices = prices[prices["date"] <= as_of - timedelta(days=7)].reset_index(drop=True)
    return analogs.analogs_from_percentiles(weeks, lv, ch, prices, as_of, cfg)


def primary(summary):
    return summary[summary["run"] == "primary"].set_index("horizon")


# --- config -------------------------------------------------------------------

def test_config_is_the_approved_rule(cfg):
    a = cfg["analogs"]
    assert a["level"] == "pct_oi_m_money_net"
    assert a["change"] == "chg_13w_pct_oi_m_money_net"
    assert a["band"] == 0.10
    assert a["sensitivity_bands"] == [0.05, 0.15]
    assert a["gap_weeks"] == 4
    assert a["horizons"] == [4, 13, 26]
    assert a["price_lag_days"] == 7
    assert a["min_nonoverlap"] == 8
    assert cfg["outcomes"]["entry_cap_days"] == 4


# --- matching -------------------------------------------------------------------

def test_band_edges_are_included_after_rounding():
    lv = np.array([0.52, 0.72, 0.62 - 0.1 - 1e-9, 0.62 + 0.1 + 1e-9, 0.62])
    ch = np.array([0.20, 0.40, 0.30, 0.30, 0.30])
    got = analogs.match_weeks(lv, ch, today=4, band=0.10, decimals=10)
    assert list(got) == [0, 1]


def test_both_percentiles_required_and_today_never_matches_itself():
    lv = np.array([0.62, math.nan, 0.62, 0.62])
    ch = np.array([math.nan, 0.30, 0.30, 0.30])
    assert list(analogs.match_weeks(lv, ch, today=3, band=0.10, decimals=10)) == [2]


def test_only_weeks_before_today_are_candidates():
    lv = np.array([0.62, 0.62, 0.62, 0.62])
    ch = np.array([0.30, 0.30, 0.30, 0.30])
    assert list(analogs.match_weeks(lv, ch, today=1, band=0.10, decimals=10)) == [0]


def test_episode_gap_rule_by_week_monday():
    mondays = [D(2020, 1, 6) + timedelta(days=7 * i) for i in range(20)]
    eps = analogs.group_episodes(mondays, [0, 1, 4, 9, 13], gap_weeks=4)
    # 0,1 together; 4 is 3 weeks after 1; 9 is 5 weeks after 4 -> new; 13 is 4 weeks after 9
    assert [(e["first"], e["last"], e["n_weeks"]) for e in eps] == [(0, 4, 3), (9, 13, 2)]


def test_episode_gap_uses_week_monday_for_holiday_monday_rows():
    # a holiday-Monday as-of row and a Tuesday row in the same ISO week share a week-Monday
    as_of = [D(2018, 12, 18), D(2018, 12, 24), D(2019, 1, 22), D(2019, 1, 29)]
    mondays = [d - timedelta(days=d.weekday()) for d in as_of]
    eps = analogs.group_episodes(mondays, [1, 2, 3], gap_weeks=4)
    # 2018-12-24 -> 2019-01-22: week-Mondays 2018-12-24 and 2019-01-21, 4 weeks -> same episode
    assert [(e["first"], e["n_weeks"]) for e in eps] == [(1, 3)]


def test_episodes_are_causal():
    mondays = [D(2020, 1, 6) + timedelta(days=7 * i) for i in range(40)]
    short = analogs.group_episodes(mondays, [0, 1, 7, 9], gap_weeks=4)
    long = analogs.group_episodes(mondays, [0, 1, 7, 9, 12, 30, 31], gap_weeks=4)
    assert [e["first"] for e in long][:len(short)] == [e["first"] for e in short]


# --- eligibility --------------------------------------------------------------------

def test_eligibility_is_by_dates_only_at_the_boundary():
    avail = D(2020, 1, 13)  # Monday
    k = 4
    edge = avail + timedelta(days=7 * k + 4 + 7)
    assert analogs.is_eligible(avail, k, edge, cap_days=4, lag_days=7)
    assert not analogs.is_eligible(avail, k, edge - timedelta(days=1), cap_days=4, lag_days=7)


# --- worked example end to end ---------------------------------------------------

def test_worked_example_counts(cfg):
    summary, episodes = run_example(cfg)
    p = primary(summary)
    assert list(p.index) == [4, 13, 26]
    assert (p["n_matching_weeks"] == 10).all() and (p["n_episodes"] == 6).all()
    assert list(p["n_eligible"]) == [5, 4, 3]
    assert list(p["n"]) == [5, 4, 3]
    assert list(p["n_nonoverlap"]) == [5, 3, 2]
    assert list(p["n_blank_return"]) == [0, 0, 0]
    assert (p["status"] == "ok").all()
    assert p.loc[4, "pct_level"] == 0.62 and p.loc[4, "pct_change"] == 0.30
    assert p.loc[4, "as_of_date"] == tue(TODAY) and p.loc[4, "available_from"] == mon(TODAY)


def test_worked_example_episodes(cfg):
    _, episodes = run_example(cfg)
    e = episodes[episodes["run"] == "primary"].reset_index(drop=True)
    assert list(e["episode"]) == [1, 2, 3, 4, 5, 6]
    assert list(e["first_week"]) == [tue(i) for i in (10, 19, 60, 80, 90, 97)]
    assert list(e["last_week"]) == [tue(i) for i in (14, 23, 60, 80, 90, 99)]
    assert list(e["n_weeks"]) == [3, 2, 1, 1, 1, 2]
    assert list(e["pct_level"]) == [0.55, 0.70, 0.62, 0.66, 0.64, 0.61]
    assert list(e["eligible_4w"]) == [True, True, True, True, True, False]
    assert list(e["eligible_13w"]) == [True, True, True, True, False, False]
    assert list(e["eligible_26w"]) == [True, True, True, False, False, False]
    assert [None if pd.isna(v) else bool(v) for v in e["nonoverlap_13w"]] == [True, False, True, True, None, None]
    assert [None if pd.isna(v) else bool(v) for v in e["nonoverlap_26w"]] == [True, False, True, None, None, None]


def test_worked_example_returns_are_log_percent_from_the_representative_week(cfg):
    _, episodes = run_example(cfg)
    e = episodes[episodes["run"] == "primary"].reset_index(drop=True)
    # E1: entry Monday of week 11, 4w exit Monday of week 15
    assert e.loc[0, "entry_date"] == mon(10)
    assert e.loc[0, "exit_date_4w"] == mon(14)
    assert e.loc[0, "ret_pct_4w"] == pytest.approx(100 * math.log(px(mon(14)) / px(mon(10))), abs=1e-12)
    assert pd.isna(e.loc[5, "ret_pct_4w"]) and e.loc[5, "exit_date_4w"] is None


def test_worked_example_is_insufficient_everywhere(cfg):
    summary, _ = run_example(cfg)
    p = primary(summary)
    for k in (4, 13, 26):
        note = p.loc[k, "note"]
        assert outcomes.INSUFFICIENT in note
        assert "every horizon is insufficient evidence" in note
        assert all(pd.isna(p.loc[k, c]) for c in ("median_pct", "mean_pct", "q25_pct", "q75_pct", "share_positive"))


def test_in_sample_caveat_on_every_summary_row(cfg):
    summary, _ = run_example(cfg)
    assert summary["note"].str.contains("in-sample caveat").all()
    assert summary["note"].str.contains("Phase 4").all()


def test_sensitivity_rows_are_labelled(cfg):
    summary, episodes = run_example(cfg)
    assert list(summary["run"].unique()) == ["primary", "sensitivity"]
    assert sorted(summary.loc[summary["run"] == "sensitivity", "band"].unique()) == [0.05, 0.15]
    assert (summary.loc[summary["run"] == "primary", "band"] == 0.10).all()
    assert summary.loc[summary["run"] == "sensitivity", "note"].str.contains("sensitivity only").all()
    assert set(episodes["run"]) == {"primary", "sensitivity"}


def test_a15_label_kept_and_week_not_excluded(cfg):
    summary, episodes = run_example(cfg, issue_weeks=(60,))
    e = episodes[episodes["run"] == "primary"].set_index("episode")
    assert e.loc[3, "known_issue"].startswith("A15")
    assert e["known_issue"].drop(index=3).isna().all()
    assert list(primary(summary)["n"]) == [5, 4, 3]


# --- statistics (sufficient case) ---------------------------------------------------

def test_statistics_when_sufficient():
    ret = np.array([-2.0, 0.0, 1.0, 3.0, 5.0, 8.0, -1.0, 4.0])
    st = analogs.describe(ret)
    assert st["median_pct"] == pytest.approx(2.0)
    assert st["mean_pct"] == pytest.approx(18.0 / 8)
    assert st["q25_pct"] == pytest.approx(np.quantile(ret, 0.25))
    assert st["q75_pct"] == pytest.approx(np.quantile(ret, 0.75))
    assert st["share_positive"] == pytest.approx(5 / 8)  # zero is not positive


def test_nonoverlap_selection_matches_phase4_count():
    mondays = [D(2020, 1, 6) + timedelta(days=7 * i) for i in (0, 3, 9, 10, 30, 31, 60)]
    for k in (4, 13, 26):
        chosen = analogs.nonoverlap_select(mondays, k)
        assert sum(chosen) == outcomes.nonoverlap_count(mondays, k)


def test_sufficient_horizon_reports_statistics(cfg):
    """Many well-separated matching weeks: 4w has >= 8 non-overlapping episodes."""
    n_weeks = 300
    lv = np.full(n_weeks, 0.05)
    ch = np.full(n_weeks, 0.95)
    reps = list(range(10, 200, 10))  # 19 single-week episodes, 10 weeks apart
    for i in reps + [n_weeks - 1]:
        lv[i], ch[i] = 0.5, 0.5
    weeks = pd.DataFrame({"as_of_date": [tue(i) for i in range(n_weeks)],
                          "available_from": [mon(i) for i in range(n_weeks)],
                          "known_issue": [None] * n_weeks})
    prices = daily_prices(START, tue(n_weeks))
    summary, _ = analogs.analogs_from_percentiles(weeks, lv, ch, prices, tue(n_weeks - 1), cfg)
    p = primary(summary)
    assert p.loc[4, "n"] == 19 and p.loc[4, "n_nonoverlap"] == 19
    expect = [100 * math.log(px(mon(i + 4)) / px(mon(i))) for i in reps]
    assert p.loc[4, "median_pct"] == pytest.approx(float(np.median(expect)))
    assert p.loc[4, "share_positive"] == 1.0
    assert outcomes.INSUFFICIENT not in p.loc[4, "note"]
    assert p.loc[26, "n_nonoverlap"] == 7 and outcomes.INSUFFICIENT in p.loc[26, "note"]
    assert "every horizon" not in p.loc[4, "note"]


# --- missing values ---------------------------------------------------------------------

def test_blank_today_gives_data_missing(cfg):
    weeks, lv, ch = example_weeks()
    lv[TODAY] = math.nan
    summary, episodes = analogs.analogs_from_percentiles(weeks, lv, ch, daily_prices(START, tue(TODAY)),
                                                         tue(TODAY), cfg)
    assert (summary["status"] == "data missing").all()
    assert summary["n"].isna().all()
    assert len(episodes) == 0


def test_missing_exit_monday_uses_cap_day(cfg):
    summary, episodes = run_example(cfg, drop=(mon(14),))
    e = episodes[episodes["run"] == "primary"].reset_index(drop=True)
    tuesday = mon(14) + timedelta(days=1)
    assert e.loc[0, "exit_date_4w"] == tuesday
    assert e.loc[0, "ret_pct_4w"] == pytest.approx(100 * math.log(px(tuesday) / px(mon(10))), abs=1e-12)
    assert primary(summary).loc[4, "n_blank_return"] == 0


def test_blank_exit_is_excluded_and_counted(cfg):
    whole_week = tuple(mon(14) + timedelta(days=d) for d in range(5))
    summary, episodes = run_example(cfg, drop=whole_week)
    p = primary(summary)
    assert p.loc[4, "n_eligible"] == 5 and p.loc[4, "n_blank_return"] == 1 and p.loc[4, "n"] == 4
    e = episodes[episodes["run"] == "primary"].reset_index(drop=True)
    assert bool(e.loc[0, "eligible_4w"]) and pd.isna(e.loc[0, "ret_pct_4w"])


@pytest.mark.parametrize("drop", [(), (mon(14),), tuple(mon(14) + timedelta(days=d) for d in range(5))],
                         ids=["no gap", "exit Monday missing", "whole exit window missing"])
def test_truncate_and_recompute_worked_example(cfg, drop):
    full = run_example(cfg, drop=drop)
    cut = run_example(cfg, drop=drop, truncate=True)
    pd.testing.assert_frame_equal(full[0], cut[0])
    pd.testing.assert_frame_equal(full[1], cut[1])


def test_later_prices_are_never_read(cfg):
    """Changing every price after as_of - 7 days changes nothing."""
    weeks, lv, ch = example_weeks()
    prices = daily_prices(START, tue(TODAY + 30))
    later = prices["date"] > tue(TODAY) - timedelta(days=7)
    bumped = prices.copy()
    bumped.loc[later, "price"] = 999.0
    a = analogs.analogs_from_percentiles(weeks, lv, ch, prices, tue(TODAY), cfg)
    b = analogs.analogs_from_percentiles(weeks, lv, ch, bumped, tue(TODAY), cfg)
    pd.testing.assert_frame_equal(a[0], b[0])
    pd.testing.assert_frame_equal(a[1], b[1])


# --- from raw values (percentiles recomputed) --------------------------------------------

def synthetic_table(n_weeks=420, seed=7):
    rng = np.random.default_rng(seed)
    lv = np.cumsum(rng.normal(0, 1, n_weeks)) + 10
    chg = np.full(n_weeks, math.nan)
    chg[13:] = lv[13:] - lv[:-13]
    return pd.DataFrame({
        "as_of_date": [tue(i) for i in range(n_weeks)],
        "available_from": [mon(i) for i in range(n_weeks)],
        "pct_oi_m_money_net": lv,
        "chg_13w_pct_oi_m_money_net": chg,
        "known_issue": [None] * n_weeks,
    })


def test_truncate_and_recompute_from_raw_values_with_missing_exit(cfg):
    table = synthetic_table()
    t = tue(len(table) - 1)
    prices = daily_prices(START, t)
    summary, episodes = analogs.analogs(table, prices, t, cfg)
    e = episodes[(episodes["run"] == "primary") & episodes["eligible_4w"].astype(bool)]
    assert len(e) >= 2, "synthetic data should give eligible episodes"
    # remove the whole exit window of the first eligible episode, and the Monday of the second
    first, second = e.iloc[0], e.iloc[1]
    exit1 = first["entry_date"] + timedelta(days=28)
    exit2 = second["entry_date"] + timedelta(days=28)
    drop = {exit1 + timedelta(days=d) for d in range(5)} | {exit2}
    prices = daily_prices(START, t, drop)
    full = analogs.analogs(table, prices, t, cfg)
    p = primary(full[0])
    assert p.loc[4, "n_blank_return"] == 1
    keep_t = table["as_of_date"] <= t
    cut = analogs.analogs(table[keep_t], prices[prices["date"] <= t - timedelta(days=7)], t, cfg)
    pd.testing.assert_frame_equal(full[0], cut[0])
    pd.testing.assert_frame_equal(full[1], cut[1])


def test_analogs_ignores_rows_after_as_of(cfg):
    table = synthetic_table()
    t = tue(380)
    prices = daily_prices(START, tue(len(table)))
    a = analogs.analogs(table, prices, t, cfg)
    b = analogs.analogs(table[table["as_of_date"] <= t].reset_index(drop=True), prices, t, cfg)
    pd.testing.assert_frame_equal(a[0], b[0])
    pd.testing.assert_frame_equal(a[1], b[1])


def test_as_of_must_be_a_row(cfg):
    table = synthetic_table()
    with pytest.raises(ValueError, match="no positioning row"):
        analogs.analogs(table, daily_prices(START, tue(10)), tue(300) + timedelta(days=1), cfg)


def test_latest_uses_last_row(cfg):
    table = synthetic_table()
    prices = daily_prices(START, tue(len(table)))
    a = analogs.latest(table, prices, cfg)
    b = analogs.analogs(table, prices, tue(len(table) - 1), cfg)
    pd.testing.assert_frame_equal(a[0], b[0])
    assert list(a[0].columns) == analogs.SUMMARY_COLUMNS
    assert list(a[1].columns) == analogs.EPISODE_COLUMNS
