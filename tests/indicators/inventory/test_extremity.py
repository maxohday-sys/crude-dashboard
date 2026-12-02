"""Unit tests for the inventory extremity table (I2.2, I2.3), on SYNTHETIC level tables.

Every level here is made up in the level table's shape (A147); no number comes from EIA or JODI.
"""
import copy
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.core.stats import prior_stats
from crude_dashboard.indicators.inventory import extremity, loader

REAL = loader.load_config()
LAB = "lease_stocks (SYNTHETIC)"        # a carried label (config [extremity] carry_labels)
E = REAL["extremity"]
COLUMNS = ["series_id", "data_date", "measure", "window", "value", "percentile", "zscore", "n_prior",
           "seasonal_baseline", "baseline_years", "baseline_dates", "known_issue"]


def weekly_levels(n=420, start=date(2004, 1, 2), first_avail=200, sid="WCESTUS1", blank=()):
    """SYNTHETIC weekly series: a seasonal wave plus a trend; the first `first_avail` weeks pre-index."""
    rows = []
    for i in range(n):
        d = start + timedelta(days=7 * i)
        v = 1000 + 50 * np.sin(2 * np.pi * i / 52.18) + i
        rows.append({"series_id": sid, "data_date": d.isoformat(),
                     "available_from": "" if i < first_avail else (d + timedelta(days=5)).isoformat(),
                     "value": "" if d.isoformat() in blank else str(int(round(v))), "unit": "thousand barrels",
                     "vintage": "v", "value_basis": "first published",
                     "known_issue": "pre" if i < first_avail else (LAB if i == 300 else "")})
    return pd.DataFrame(rows)


def monthly_levels(n_years=10, sid="JODI_OECD_EUROPE_CRUDEOIL", blank=()):
    """SYNTHETIC monthly series from 2010-01."""
    from crude_dashboard.indicators.inventory.levels import month_end
    rows = []
    for k in range(12 * n_years):
        m = f"{2010 + k // 12}-{k % 12 + 1:02d}"
        rows.append({"series_id": sid, "data_date": month_end(m), "available_from": "2026-11-22",
                     "value": "" if m in blank else f"{2000 + 7.25 * k + 30 * np.cos(k):.4f}",
                     "unit": "thousand barrels", "vintage": "v", "value_basis": "latest revised",
                     "known_issue": "q3 label"})
    return pd.DataFrame(rows)


def series(rows):
    return pd.DataFrame([{"id": sid, "frequency": f} for sid, f in rows])


def run(lev, ser):
    return extremity.compute(lev, ser, REAL)


def pick(t, sid, d, measure, window):
    r = t[(t["series_id"] == sid) & (t["data_date"] == d) & (t["measure"] == measure) & (t["window"] == window)]
    assert len(r) == 1
    return r.iloc[0]


# ---------------------------------------------------------------- matching the same period

def test_same_week_within_three_days_each_year():
    dates = [date(2020, 1, 3) + timedelta(days=7 * i) for i in range(400)]
    t = date(2026, 6, 12)
    got = extremity.same_period_dates(dates, t, "weekly", E)
    assert len(got) == 5
    for k, g in enumerate(got, start=1):
        assert abs((g - t.replace(year=t.year - k)).days) <= 3


def test_29_february_moves_to_28_february():
    t = date(2024, 2, 29)
    dates = [date(2023, 2, 28), date(2022, 3, 1), date(2021, 2, 26), date(2020, 3, 2), date(2019, 2, 25)]
    got = extremity.same_period_dates(dates, t, "weekly", E)
    assert got == [date(2023, 2, 28), date(2022, 3, 1), date(2021, 2, 26), date(2020, 3, 2), date(2019, 2, 25)]


def test_a_year_with_no_week_within_tolerance_is_missing():
    t = date(2024, 6, 14)
    dates = [date(2023, 6, 16), date(2022, 6, 17), date(2021, 6, 22)]      # 2022 is 3 days off, 2021 is 8
    assert extremity.same_period_dates(dates, t, "weekly", E) == [date(2023, 6, 16), date(2022, 6, 17), None,
                                                                   None, None]


def test_monthly_same_calendar_month():
    dates = [date(2019 + k // 12, k % 12 + 1, 28) for k in range(84)]
    got = extremity.same_period_dates(dates, date(2025, 3, 31), "monthly", E)
    assert [(g.year, g.month) for g in got] == [(2024, 3), (2023, 3), (2022, 3), (2021, 3), (2020, 3)]


# ---------------------------------------------------------------- the table

def test_columns_measures_and_windows():
    t = run(weekly_levels(), series([("WCESTUS1", "weekly")]))
    assert list(t.columns) == COLUMNS
    assert set(t["measure"]) == {"level", "seasonal_dev", "change_1", "change_1_seasonal"}   # I2.3 adds the changes
    assert set(t["window"]) == {"expanding", "rolling"}


def test_rows_only_where_available_from_exists_but_history_counts_pre_index():
    lev = weekly_levels()
    t = run(lev, series([("WCESTUS1", "weekly")]))
    first_avail = lev.loc[lev["available_from"] != "", "data_date"].min()
    assert t["data_date"].min() == first_avail
    r = pick(t, "WCESTUS1", first_avail, "level", "expanding")
    assert int(r["n_prior"]) == 200                                    # all 200 pre-index weeks are prior history


def test_level_percentiles_equal_core_prior_stats():
    lev = weekly_levels()
    t = run(lev, series([("WCESTUS1", "weekly")]))
    vals = pd.to_numeric(lev["value"])
    exp = prior_stats(vals, min_prior=156)
    rol = prior_stats(vals, min_prior=260, window=260)
    i = 350
    d = lev["data_date"][i]
    a, b = pick(t, "WCESTUS1", d, "level", "expanding"), pick(t, "WCESTUS1", d, "level", "rolling")
    assert a["percentile"] == exp["percentile"][i] and a["zscore"] == exp["zscore"][i]
    assert int(a["n_prior"]) == i and b["percentile"] == rol["percentile"][i] and int(b["n_prior"]) == 260


def test_seasonal_deviation_and_its_baseline():
    lev = weekly_levels()
    t = run(lev, series([("WCESTUS1", "weekly")]))
    d = lev["data_date"][400]
    r = pick(t, "WCESTUS1", d, "seasonal_dev", "expanding")
    dates = [date.fromisoformat(x) for x in lev["data_date"]]
    base = extremity.same_period_dates(dates, date.fromisoformat(d), "weekly", E)
    vals = dict(zip(lev["data_date"], pd.to_numeric(lev["value"])))
    mean = np.mean([vals[b.isoformat()] for b in base])
    assert r["seasonal_baseline"] == mean and r["value"] == vals[d] - mean
    assert int(r["baseline_years"]) == 5 and r["baseline_dates"] == ";".join(b.isoformat() for b in base)


def test_seasonal_deviation_blank_unless_all_five_years_exist():
    lev = weekly_levels()
    d = lev["data_date"][400]
    one_back = extremity.same_period_dates([date.fromisoformat(x) for x in lev["data_date"]],
                                           date.fromisoformat(d), "weekly", E)[2].isoformat()
    t = run(weekly_levels(blank={one_back}), series([("WCESTUS1", "weekly")]))
    r = pick(t, "WCESTUS1", d, "seasonal_dev", "expanding")
    assert pd.isna(r["value"]) and pd.isna(r["percentile"]) and r["baseline_dates"] == ""
    assert pd.isna(r["baseline_years"])


def test_seasonal_percentile_ranks_against_prior_deviations():
    lev = weekly_levels(n=520)
    t = run(lev, series([("WCESTUS1", "weekly")]))
    dev = t[(t["measure"] == "seasonal_dev") & (t["window"] == "expanding")].set_index("data_date")
    full = extremity.seasonal_series(lev, "weekly", REAL)        # every week, pre-index included
    st = prior_stats(full["seasonal_dev"].to_numpy(), min_prior=156)
    d = lev["data_date"][500]
    assert not pd.isna(dev.loc[d, "percentile"])
    i = list(full["data_date"]).index(d)
    assert dev.loc[d, "percentile"] == st["percentile"][i] and int(dev.loc[d, "n_prior"]) == int(st["n_prior"][i])


def test_monthly_series_use_the_monthly_windows():
    lev = monthly_levels()
    t = run(lev, series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")]))
    vals = pd.to_numeric(lev["value"])
    st = prior_stats(vals, min_prior=36)
    rol = prior_stats(vals, min_prior=60, window=60)
    for i in (35, 36, 59, 60, 100):
        d = lev["data_date"][i]
        assert pick(t, "JODI_OECD_EUROPE_CRUDEOIL", d, "level", "expanding")["percentile"] == st["percentile"][i] \
            or (pd.isna(st["percentile"][i]) and pd.isna(pick(t, "JODI_OECD_EUROPE_CRUDEOIL", d, "level", "expanding")["percentile"]))
        rr = pick(t, "JODI_OECD_EUROPE_CRUDEOIL", d, "level", "rolling")["percentile"]
        assert rr == rol["percentile"][i] or (pd.isna(rr) and pd.isna(rol["percentile"][i]))
    assert pd.isna(pick(t, "JODI_OECD_EUROPE_CRUDEOIL", lev["data_date"][35], "level", "expanding")["percentile"])
    assert not pd.isna(pick(t, "JODI_OECD_EUROPE_CRUDEOIL", lev["data_date"][36], "level", "expanding")["percentile"])


def test_blank_month_gives_blank_row_and_keeps_labels():
    lev = monthly_levels(blank={"2018-05"})
    t = run(lev, series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")]))
    r = pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2018-05-31", "level", "expanding")
    assert pd.isna(r["value"]) and pd.isna(r["percentile"]) and r["known_issue"] == "q3 label"
    # the blank month is not counted as a prior value next month
    nxt = pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2018-06-30", "level", "expanding")
    assert int(nxt["n_prior"]) == lev.index[lev["data_date"] == "2018-06-30"][0] - 1


def test_own_known_issue_carried():
    lev = weekly_levels()
    t = run(lev, series([("WCESTUS1", "weekly")]))
    assert pick(t, "WCESTUS1", lev["data_date"][300], "level", "rolling")["known_issue"] == LAB


def test_truncate_and_recompute():
    lev = weekly_levels()
    ser = series([("WCESTUS1", "weekly")])
    full = run(lev, ser)
    cut = lev["data_date"][330]
    part = run(lev[lev["data_date"] <= cut].reset_index(drop=True), ser)
    a = full[full["data_date"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, part.reset_index(drop=True))


def test_unknown_frequency_stops():
    from crude_dashboard.core.errors import DataError
    with pytest.raises(DataError, match="frequency"):
        run(weekly_levels(), series([("WCESTUS1", "daily")]))


# ---------------------------------------------------------------- reviewer round 1 (I2.2)

def test_baseline_week_labels_reach_the_seasonal_deviation():
    # A132 D1/D6: a statistic whose baseline includes a labelled week carries the label
    lev = weekly_levels(n=520)
    t = run(lev, series([("WCESTUS1", "weekly")]))
    dev = t[(t["measure"] == "seasonal_dev") & (t["window"] == "expanding")].dropna(subset=["value"])
    w300 = lev["data_date"][300]
    has = dev[dev["baseline_dates"].str.contains(w300)]
    assert len(has) == 4                                   # one to four years later, within the fixture
    assert (has["known_issue"] == LAB).all()
    clean = dev[~dev["baseline_dates"].str.contains(w300) & (dev["data_date"] != w300)]
    assert len(clean) and (clean["known_issue"] == "").all()
    # the pre-index timing label (A132 D2) is not carried: it describes the week, not a data issue
    pre_only = dev[dev["baseline_dates"].str.contains(lev["data_date"][150])]
    assert len(pre_only) and not pre_only["known_issue"].str.contains("pre").any()
    # the level row itself is not labelled by its neighbours
    d = has.iloc[0]["data_date"]
    assert pick(t, "WCESTUS1", d, "level", "expanding")["known_issue"] == ""


def test_labels_are_joined_without_duplicates():
    lev = monthly_levels()
    t = run(lev, series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")]))
    r = pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2016-06-30", "seasonal_dev", "rolling")
    assert r["known_issue"] == "q3 label"


def test_monthly_seasonal_deviation_on_month_end_dates():
    lev = monthly_levels()
    t = run(lev, series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")]))
    r = pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2016-02-29", "seasonal_dev", "expanding")
    want = ["2015-02-28", "2014-02-28", "2013-02-28", "2012-02-29", "2011-02-28"]
    assert r["baseline_dates"] == ";".join(want)
    vals = dict(zip(lev["data_date"], pd.to_numeric(lev["value"])))
    mean = np.mean([vals[d] for d in want])
    assert r["seasonal_baseline"] == mean and r["value"] == vals["2016-02-29"] - mean


def test_two_candidates_in_one_year_stop():
    from crude_dashboard.core.errors import DataError
    t = date(2024, 6, 14)
    with pytest.raises(DataError, match="match"):
        extremity.same_period_dates([date(2023, 6, 12), date(2023, 6, 16)], t, "weekly", E)


def test_unsorted_input_gives_the_same_table():
    lev = weekly_levels()
    ser = series([("WCESTUS1", "weekly")])
    a = run(lev, ser)
    b = run(lev.sample(frac=1, random_state=7).reset_index(drop=True), ser)
    pd.testing.assert_frame_equal(a, b)


# ---------------------------------------------------------------- I2.3: the 1-period change

def test_change_1_by_date_not_row_offset():
    lev = weekly_levels()
    gap = lev["data_date"][330]
    lev = lev[lev["data_date"] != gap].reset_index(drop=True)          # a week with no row
    t = run(lev, series([("WCESTUS1", "weekly")]))
    vals = dict(zip(lev["data_date"], pd.to_numeric(lev["value"])))
    d = lev["data_date"][340]
    prev = (date.fromisoformat(d) - timedelta(days=7)).isoformat()
    assert pick(t, "WCESTUS1", d, "change_1", "expanding")["value"] == vals[d] - vals[prev]
    after = (date.fromisoformat(gap) + timedelta(days=7)).isoformat()
    assert pd.isna(pick(t, "WCESTUS1", after, "change_1", "expanding")["value"])   # base week missing


def test_change_1_percentiles_equal_core_prior_stats():
    lev = weekly_levels(n=520)
    t = run(lev, series([("WCESTUS1", "weekly")]))
    v = pd.to_numeric(lev["value"]).to_numpy()
    ch = np.concatenate([[np.nan], v[1:] - v[:-1]])
    exp, rol = prior_stats(ch, min_prior=156), prior_stats(ch, min_prior=260, window=260)
    i = 500
    a = pick(t, "WCESTUS1", lev["data_date"][i], "change_1", "expanding")
    b = pick(t, "WCESTUS1", lev["data_date"][i], "change_1", "rolling")
    assert a["percentile"] == exp["percentile"][i] and int(a["n_prior"]) == int(exp["n_prior"][i])
    assert b["percentile"] == rol["percentile"][i] and a["zscore"] == exp["zscore"][i]
    assert b["zscore"] == rol["zscore"][i]


def test_change_1_seasonal_against_same_week_changes():
    lev = weekly_levels(n=520)
    t = run(lev, series([("WCESTUS1", "weekly")]))
    v = dict(zip(lev["data_date"], pd.to_numeric(lev["value"])))
    dates = [date.fromisoformat(x) for x in lev["data_date"]]
    d = lev["data_date"][500]
    base = extremity.same_period_dates(dates[1:], date.fromisoformat(d), "weekly", E)

    def ch(x):
        return v[x.isoformat()] - v[(x - timedelta(days=7)).isoformat()]
    mean = np.mean([ch(b) for b in base])
    r = pick(t, "WCESTUS1", d, "change_1_seasonal", "expanding")
    assert r["seasonal_baseline"] == mean and r["value"] == ch(date.fromisoformat(d)) - mean
    assert r["baseline_dates"] == ";".join(b.isoformat() for b in base) and int(r["baseline_years"]) == 5


def test_monthly_change_uses_the_previous_calendar_month():
    lev = monthly_levels(blank={"2015-03"})
    t = run(lev, series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")]))
    v = dict(zip(lev["data_date"], pd.to_numeric(lev["value"].replace("", np.nan))))
    assert pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2015-02-28", "change_1", "expanding")["value"] == \
        v["2015-02-28"] - v["2015-01-31"]
    assert pd.isna(pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2015-04-30", "change_1", "expanding")["value"])


def test_change_carries_the_base_week_label():
    lev = weekly_levels(n=520)
    t = run(lev, series([("WCESTUS1", "weekly")]))
    nxt = lev["data_date"][301]                                       # its base week, 300, is labelled
    assert pick(t, "WCESTUS1", nxt, "change_1", "rolling")["known_issue"] == LAB
    assert pick(t, "WCESTUS1", lev["data_date"][302], "change_1", "rolling")["known_issue"] == ""
    assert pick(t, "WCESTUS1", nxt, "level", "rolling")["known_issue"] == ""


# ---------------------------------------------------------------- I2.3 reviewer round 1

def test_change_1_seasonal_carries_baseline_and_baseline_base_labels():
    lev = weekly_levels(n=520)
    t = run(lev, series([("WCESTUS1", "weekly")]))
    cs = t[(t["measure"] == "change_1_seasonal") & (t["window"] == "expanding")].dropna(subset=["value"])
    w300, w301 = lev["data_date"][300], lev["data_date"][301]
    via_base = cs[cs["baseline_dates"].str.contains(w301)]            # baseline week 301, its base is 300
    via_self = cs[cs["baseline_dates"].str.contains(w300)]
    assert len(via_base) and (via_base["known_issue"] == LAB).all()
    assert len(via_self) and (via_self["known_issue"] == LAB).all()
    clean = cs[~cs["baseline_dates"].str.contains(w300) & ~cs["baseline_dates"].str.contains(w301)
               & ~cs["data_date"].isin([w300, w301])]
    assert len(clean) and (clean["known_issue"] == "").all()


def test_monthly_change_matched_by_date_and_across_january():
    lev = monthly_levels()
    lev = lev[lev["data_date"] != "2015-03-31"].reset_index(drop=True)      # no row for 2015-03
    t = run(lev, series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")]))
    v = dict(zip(lev["data_date"], pd.to_numeric(lev["value"])))
    assert pd.isna(pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2015-04-30", "change_1", "expanding")["value"])
    assert pick(t, "JODI_OECD_EUROPE_CRUDEOIL", "2016-01-31", "change_1", "expanding")["value"] == \
        v["2016-01-31"] - v["2015-12-31"]


def test_truncate_and_recompute_covers_change_1_seasonal():
    lev = weekly_levels(n=520)
    ser = series([("WCESTUS1", "weekly")])
    full = run(lev, ser)
    cut = lev["data_date"][480]
    part = run(lev[lev["data_date"] <= cut].reset_index(drop=True), ser)
    a = full[full["data_date"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, part.reset_index(drop=True))
    cs = a[(a["measure"] == "change_1_seasonal") & a["percentile"].notna()]
    assert len(cs) > 20


def test_truncate_and_recompute_monthly():
    lev = monthly_levels(n_years=12)
    ser = series([("JODI_OECD_EUROPE_CRUDEOIL", "monthly")])
    full = run(lev, ser)
    cut = lev["data_date"][130]
    part = run(lev[lev["data_date"] <= cut].reset_index(drop=True), ser)
    a = full[full["data_date"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, part.reset_index(drop=True))
    assert a[(a["measure"] == "change_1_seasonal") & a["percentile"].notna()].shape[0] > 10
