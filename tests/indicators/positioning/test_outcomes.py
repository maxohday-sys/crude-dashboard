"""Phase 4: price alignment, log returns and descriptive statistics, on hand-made data.

Hand-worked alignment example (weekly rows: Tuesday as-of, Monday available_from):

  row  as_of   avail   price on as_of   entry (first price avail..avail+4)
  r0   09-22   09-28   100              09-28 101 (gap 0)
  r1   09-29   10-05   102              10-06 104 (gap 1: no price Mon 10-05)
  r2   10-06   10-12   104              10-12 105 (gap 0)
  r3   10-13   10-19   blank (holiday)  blank (no price 10-19..10-23)
  r4   10-20   10-26   blank            10-26 110 (gap 0)

Same-period 1w (option A): r1 ln(102/100), r2 ln(104/102), r3 and r4 blank.
Forward 1w (option B): r0 ln(104/101), r1 ln(105/104), r2 blank (r3 entry blank),
r3 blank, r4 blank (no later row). Forward 2w: r0 ln(105/101), r2 ln(110/105).
"""
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from crude_dashboard.indicators.positioning import outcomes

D = date


def weeks(as_ofs):
    return pd.DataFrame({"as_of_date": as_ofs,
                         "available_from": [d + timedelta(days=6) for d in as_ofs]})


def prices(pairs):
    return pd.DataFrame({"date": [d for d, _ in pairs],
                         "price": pd.Series([p for _, p in pairs], dtype="float64")})


AS_OF = [D(2026, 9, 22), D(2026, 9, 29), D(2026, 10, 6), D(2026, 10, 13), D(2026, 10, 20)]
PRICES = [(D(2026, 9, 22), 100.0), (D(2026, 9, 28), 101.0), (D(2026, 9, 29), 102.0),
          (D(2026, 10, 6), 104.0), (D(2026, 10, 12), 105.0), (D(2026, 10, 26), 110.0)]


@pytest.fixture
def aligned():
    return outcomes.price_table(weeks(AS_OF), prices(PRICES), horizons=(1, 2), cap_days=4)


def col(df, name):
    return [None if pd.isna(v) else v for v in df[name]]


def test_same_period_price_is_on_the_as_of_date(aligned):
    assert col(aligned, "price_asof") == [100.0, 102.0, 104.0, None, None]


def test_entry_is_first_price_on_or_after_available_from(aligned):
    assert col(aligned, "entry_date") == [D(2026, 9, 28), D(2026, 10, 6), D(2026, 10, 12), None,
                                          D(2026, 10, 26)]
    assert col(aligned, "entry_gap_days") == [0, 1, 0, None, 0]
    assert str(aligned["entry_gap_days"].dtype) == "Int64"
    assert col(aligned, "entry_price") == [101.0, 104.0, 105.0, None, 110.0]


def test_same_period_returns(aligned):
    r = col(aligned, "same_ret_1w")
    assert r[0] is None and r[3] is None and r[4] is None
    assert r[1] == pytest.approx(math.log(102 / 100), abs=1e-15)
    assert r[2] == pytest.approx(math.log(104 / 102), abs=1e-15)
    assert col(aligned, "same_ret_2w")[2] == pytest.approx(math.log(104 / 100), abs=1e-15)


def test_forward_returns(aligned):
    f1 = col(aligned, "fwd_ret_1w")
    assert f1[0] == pytest.approx(math.log(104 / 101), abs=1e-15)
    assert f1[1] == pytest.approx(math.log(105 / 104), abs=1e-15)
    assert f1[2:] == [None, None, None]
    assert col(aligned, "fwd_exit_date_1w") == [D(2026, 10, 6), D(2026, 10, 12), None, None, None]
    f2 = col(aligned, "fwd_ret_2w")
    assert f2[0] == pytest.approx(math.log(105 / 101), abs=1e-15)
    assert f2[1] is None and f2[3] is None and f2[4] is None
    assert f2[2] == pytest.approx(math.log(110 / 105), abs=1e-15)


def test_entry_cap_is_inclusive_of_day_four():
    w = weeks([D(2026, 10, 13)])  # available_from Mon 10-19
    fri = outcomes.price_table(w, prices([(D(2026, 10, 23), 90.0)]), horizons=(1,), cap_days=4)
    assert col(fri, "entry_date") == [D(2026, 10, 23)] and col(fri, "entry_gap_days") == [4]
    nxt = outcomes.price_table(w, prices([(D(2026, 10, 26), 90.0)]), horizons=(1,), cap_days=4)
    assert col(nxt, "entry_date") == [None] and col(nxt, "entry_price") == [None]


def test_never_uses_an_earlier_price():
    # price only on the Friday before available_from: no entry, no as-of price
    w = weeks([D(2026, 10, 13)])
    res = outcomes.price_table(w, prices([(D(2026, 10, 12), 90.0), (D(2026, 10, 16), 91.0)]),
                               horizons=(1,), cap_days=4)
    assert col(res, "price_asof") == [None] and col(res, "entry_price") == [None]


def test_missing_week_blanks_the_return_instead_of_shifting():
    # r1 absent: r0's 1-week forward and r2's 1-week same-period returns are blank
    res = outcomes.price_table(weeks([AS_OF[0], AS_OF[2]]), prices(PRICES), horizons=(1, 2), cap_days=4)
    assert col(res, "fwd_ret_1w") == [None, None]
    assert col(res, "same_ret_1w") == [None, None]
    assert col(res, "same_ret_2w")[1] == pytest.approx(math.log(104 / 100), abs=1e-15)


def test_no_look_ahead_in_same_period_or_entry():
    short = outcomes.price_table(weeks(AS_OF[:3]), prices(PRICES[:5]), horizons=(1, 2), cap_days=4)
    full = outcomes.price_table(weeks(AS_OF), prices(PRICES), horizons=(1, 2), cap_days=4)
    for c in ["price_asof", "entry_date", "entry_gap_days", "entry_price", "same_ret_1w", "same_ret_2w"]:
        assert col(short, c) == col(full, c)[:3], c


def test_price_table_rejects_bad_input():
    with pytest.raises(ValueError, match="ascending"):
        outcomes.price_table(weeks([AS_OF[1], AS_OF[0]]), prices(PRICES), horizons=(1,), cap_days=4)
    with pytest.raises(ValueError, match="ascending"):
        outcomes.price_table(weeks(AS_OF), prices(PRICES[::-1]), horizons=(1,), cap_days=4)


# --- statistics ---------------------------------------------------------------------

def test_spearman_no_ties():
    # rank differences all 1: rho = 1 - 6 * 8 / (8 * 63) = 0.904762
    x = [10, 20, 30, 40, 50, 60, 70, 80]
    y = [0.02, 0.01, 0.04, 0.03, 0.06, 0.05, 0.08, 0.07]
    assert outcomes.spearman(x, y) == pytest.approx(1 - 48 / 504, abs=1e-12)


def test_spearman_ties_use_average_ranks():
    # ranks x 1, 2.5, 2.5, 4 vs 1..4: 4.5 / sqrt(4.5 * 5) = 0.948683
    assert outcomes.spearman([1, 2, 2, 3], [1, 2, 3, 4]) == pytest.approx(4.5 / math.sqrt(22.5), abs=1e-12)


def test_spearman_constant_is_blank():
    assert math.isnan(outcomes.spearman([1, 1, 1], [1, 2, 3]))


def test_nonoverlap_count_is_greedy():
    base = D(2026, 1, 5)
    mondays = [base + timedelta(weeks=w) for w in (0, 1, 2, 5, 9, 10, 13)]
    # k = 4: picks weeks 0, 5, 9, 13
    assert outcomes.nonoverlap_count(mondays, 4) == 4
    assert outcomes.nonoverlap_count(mondays, 1) == 7
    assert outcomes.nonoverlap_count([], 4) == 0


def test_overlap_example_12_rows_k4():
    # 12 weekly rows; a 4-week change exists from row 4, so 8 changes, 4 offsets of 2 each
    base = D(2026, 1, 5)
    mondays = [base + timedelta(weeks=w) for w in range(12)]
    x = [np.nan] * 4 + [10, 20, 30, 40, 50, 60, 70, 80]
    y = [np.nan] * 4 + [0.02, 0.01, 0.04, 0.03, 0.06, 0.05, 0.08, 0.07]
    s = outcomes.pair_summary(mondays, x, y, k=4, min_n=8)
    assert s["n"] == 8
    assert s["n_nonoverlap"] == 2
    assert s["n_offsets"] == 4
    assert s["n_per_offset_min"] == 2 and s["n_per_offset_max"] == 2
    assert s["spearman"] == pytest.approx(1 - 48 / 504, abs=1e-12)
    # 2 observations per offset is too few for a per-offset correlation
    assert math.isnan(s["spearman_offset_min"]) and math.isnan(s["spearman_offset_max"])
    assert s["sign_agree_share"] == 1.0 and s["n_zero"] == 0


def test_offset_spearman_range():
    # k = 2, 16 rows -> 2 offsets of 8; offset 0 perfectly ordered, offset 1 reversed
    base = D(2026, 1, 5)
    mondays = [base + timedelta(weeks=w) for w in range(16)]
    x = list(range(16))
    y = [v if v % 2 == 0 else -v for v in range(16)]
    s = outcomes.pair_summary(mondays, x, y, k=2, min_n=8)
    assert s["n_per_offset_min"] == 8
    assert s["spearman_offset_max"] == pytest.approx(1.0)
    assert s["spearman_offset_min"] == pytest.approx(-1.0)


def test_sign_agreement_excludes_zeros():
    base = D(2026, 1, 5)
    mondays = [base + timedelta(weeks=w) for w in range(6)]
    x = [1, -1, 0, 2, -3, 4]
    y = [0.1, 0.1, 0.2, -0.1, -0.2, 0.0]
    s = outcomes.pair_summary(mondays, x, y, k=1, min_n=8)
    # pairs without a zero: (1,.1) agree, (-1,.1) no, (2,-.1) no, (-3,-.2) agree
    assert s["n_zero"] == 2
    assert s["sign_agree_share"] == 0.5


def test_buckets_hand_example():
    base = D(2026, 1, 5)
    mondays = [base + timedelta(weeks=w) for w in range(9)]
    pct = [0.05, 0.05, 0.05, 0.5, 0.95, 0.95, np.nan, 0.1, 0.9]
    y = [0.01, -0.02, 0.03, 0.0, 0.1, 0.2, 0.3, np.nan, 0.4]
    rows = {r["bucket"]: r for r in outcomes.bucket_summary(mondays, pct, y, k=1, bands=(0.1, 0.9), min_n=3)}
    low = rows["below 0.1"]
    assert low["n"] == 3 and low["n_nonoverlap"] == 3 and low["note"] is None
    assert low["median"] == pytest.approx(0.01)
    assert low["mean"] == pytest.approx(0.02 / 3)
    assert low["q25"] == pytest.approx(-0.005) and low["q75"] == pytest.approx(0.02)
    assert low["share_positive"] == pytest.approx(2 / 3)
    # 0.5 and 0.9 are mid (bounds inclusive); 0.1 has no price change, so it is not counted
    mid = rows["0.1 to 0.9"]
    assert mid["n"] == 2 and mid["note"] == "insufficient evidence" and math.isnan(mid["median"])
    high = rows["above 0.9"]
    assert high["n"] == 2 and high["note"] == "insufficient evidence" and math.isnan(high["mean"])
    nop = rows["no percentile"]
    assert nop["n"] == 1 and math.isnan(nop["median"])


def test_bucket_overlap_makes_evidence_insufficient():
    # 8 consecutive weeks in one bucket with k = 4: only 2 non-overlapping observations
    base = D(2026, 1, 5)
    mondays = [base + timedelta(weeks=w) for w in range(8)]
    rows = {r["bucket"]: r for r in outcomes.bucket_summary(
        mondays, [0.95] * 8, [0.01 * i for i in range(8)], k=4, bands=(0.1, 0.9), min_n=8)}
    assert rows["above 0.9"]["n"] == 8
    assert rows["above 0.9"]["n_nonoverlap"] == 2
    assert rows["above 0.9"]["note"] == "insufficient evidence"
    assert math.isnan(rows["above 0.9"]["median"])
    assert rows["below 0.1"]["n"] == 0 and rows["below 0.1"]["note"] == "insufficient evidence"


def test_no_p_values_or_significance_columns():
    for name in outcomes.SUMMARY_COLUMNS + outcomes.BUCKET_COLUMNS:
        assert not any(w in name for w in ("p_value", "pvalue", "signif", "t_stat"))
