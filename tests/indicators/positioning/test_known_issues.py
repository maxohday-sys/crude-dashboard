"""A15: the 2021-01-12 swap spread outlier is kept and labelled, never altered."""
from datetime import date

import pandas as pd

from crude_dashboard.indicators.positioning import levels

from .test_levels import make_futonly, tuesdays

OUTLIER = date(2021, 1, 12)


def outlier_table(cfg):
    # SYNTHETIC jump of 40,000 contracts on the A15 date (Max, E5, 2 Dec 2026; the real size is not used here)
    ds = tuesdays(date(2020, 12, 1), 70)  # to 2022-03-29
    rows = [{"swap_spread": 150 + (40_000 if d >= OUTLIER else 0),
             "open_interest": 1000 + (40_000 if d >= OUTLIER else 0)} for d in ds]
    return levels.build_table(make_futonly(ds, rows), cfg).set_index("as_of_date")


def test_config_lists_a15(cfg):
    (issue,) = [i for i in cfg["known_issues"] if i["id"] == "A15"]
    assert issue["date"] == OUTLIER
    assert issue["fields"] == ["swap_spread"]
    assert issue["affects"] == ["swap_spread", "open_interest", "pct_oi_*"]
    assert issue["note"]


def test_label_names_issue_date_and_field(cfg):
    label = outlier_table(cfg).loc[OUTLIER, "known_issue"]
    assert "A15" in label and "2021-01-12" in label and "swap_spread" in label
    assert "affects swap_spread, open_interest, pct_oi_*" in label


def test_affected_measures(cfg):
    (issue,) = [i for i in cfg["known_issues"] if i["id"] == "A15"]
    hit = {m for m in levels.CONTRACT_MEASURES + levels.PCT_MEASURES if levels.issue_affects(issue, m)}
    assert hit == {"swap_spread", "open_interest", *levels.PCT_MEASURES}


def test_label_window_edges(cfg):
    t = outlier_table(cfg)["known_issue"]
    assert pd.isna(t[date(2021, 1, 5)])  # before the jump
    assert not pd.isna(t[date(2021, 1, 19)])  # 2w+ windows include it
    assert not pd.isna(t[date(2022, 1, 4)])  # 52w base 2021-01-05: includes the jump
    assert pd.isna(t[date(2022, 1, 11)])  # 52w base 2021-01-12: excludes it


def test_values_not_altered(cfg):
    t = outlier_table(cfg)
    assert t.loc[OUTLIER, "swap_spread"] == 150 + 40_000
    assert t.loc[OUTLIER, "chg_1w_swap_spread"] == 40_000


def test_table_is_levels_then_changes_then_label(cfg):
    fut = make_futonly(tuesdays(date(2011, 1, 4), 3))
    t = levels.build_table(fut, cfg)
    lv = levels.compute_levels(fut)
    ch = levels.compute_changes(lv)
    assert list(t.columns) == list(lv.columns) + list(ch.columns[2:]) + ["known_issue"]
    assert t["known_issue"].isna().all()
