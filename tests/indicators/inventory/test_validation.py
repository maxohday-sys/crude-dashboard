"""Unit tests for the inventory WPSR checks, on SYNTHETIC data (conftest.py)."""
import copy
from datetime import date, timedelta

import pandas as pd
import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import loader, validation as v

from .conftest import fridays

CFG = loader.load_config()
W = fridays(date(2014, 12, 12), 6)  # 2014-12-12 ... 2015-01-16


def _long(rows):
    """rows: [(id, name, date, value)] -> long frame as the loader returns it."""
    return pd.DataFrame({"series_id": [r[0] for r in rows], "name": [r[1] for r in rows],
                         "date": pd.Series([r[2] for r in rows], dtype="object"),
                         "value": pd.array([r[3] for r in rows], dtype="Int64")})


def test_check_series_by_id_and_exact_name():
    long = _long([("A", "Name A", W[0], 1), ("A", "Name A", W[1], 2)])
    info = v.check_series(long, {"A": "Name A"})
    assert (info[0].first, info[0].last, info[0].n) == (W[0], W[1], 2)
    with pytest.raises(DataError, match="not found"):
        v.check_series(long, {"B": "Name B"})
    with pytest.raises(DataError, match="name"):
        v.check_series(long, {"A": "Name  A"})


def test_weeks_fridays_gaps_reported_not_filled():
    weeks = [W[0], W[1], W[3]]
    assert v.check_weeks(weeks) == [(W[1], W[3], 14)]
    with pytest.raises(DataError, match="Friday"):
        v.check_weeks([W[0], W[1] + timedelta(days=1)])
    with pytest.raises(DataError, match="ascending"):
        v.check_weeks([W[0], W[2], W[1]])
    with pytest.raises(DataError, match="ascending"):
        v.check_weeks([W[0], W[0]])


def test_derived_products_and_identity_counts():
    wide = pd.DataFrame({"T": [10, 20, 30, None], "C": [4, 5, 6, 7]}, index=W[:4]).astype("Int64")
    out = v.add_derived(wide, {"id": "P", "minuend": "T", "subtrahend": "C"})
    assert out["P"].tolist()[:3] == [6, 15, 24] and pd.isna(out["P"].iloc[3])
    wide = pd.DataFrame({"T": [10, 21, 30, 40], "a": [4, 10, 15, None], "b": [6, 10, 15, 1]},
                        index=W[:4]).astype("Int64")
    r = v.identity_check(wide, "t", "T", ["a", "b"])
    assert (r.n_weeks, r.n_exact, r.diff_counts, r.largest) == (3, 2, {0: 2, 1: 1}, [(W[1], 1)])
    r = v.identity_check(wide, "t", "T", ["a", "b"], before=W[1])
    assert (r.n_weeks, r.n_exact) == (1, 1)


def _issue(release, week, irregular=False):
    return loader.Issue(release, week, week if irregular else release, irregular, "h")


def test_availability_from_index_and_pre_index_label():
    issues = [_issue(W[2] + timedelta(days=5), W[2]), _issue(W[3] + timedelta(days=12), W[3], True),
              _issue(W[4] + timedelta(days=6), W[4])]
    av = v.availability(W[:5], issues, "before the issue index (X)")
    assert av["available_from"].tolist()[:2] == [None, None]
    assert av["timing_label"].tolist()[:2] == ["before the issue index (X)"] * 2
    assert av["available_from"].tolist()[2:] == [W[2] + timedelta(days=5), W[3] + timedelta(days=12),
                                                 W[4] + timedelta(days=6)]
    counts, long_gaps = v.timing_distribution(av)
    assert counts == {5: 1, 6: 1, 12: 1}
    assert long_gaps == [(12, W[3], W[3] + timedelta(days=12))]


def test_availability_no_look_ahead_truncate_and_recompute():
    issues = [_issue(w + timedelta(days=5), w) for w in W]
    full = v.availability(W, issues, "x")
    part = v.availability(W[:4], issues[:4], "x")
    pd.testing.assert_frame_equal(full.iloc[:4].reset_index(drop=True), part)


def test_availability_stops_on_missing_or_duplicate_week():
    issues = [_issue(w + timedelta(days=5), w) for w in (W[0], W[2])]
    with pytest.raises(DataError, match="no issue"):
        v.availability(W[:3], issues, "x")
    with pytest.raises(DataError, match="absent from the series"):
        v.availability(W[:2], issues, "x")
    with pytest.raises(DataError, match="two issues"):
        v.availability(W[:1], [issues[0], _issue(W[0] + timedelta(days=6), W[0])], "x")


def test_guard():
    av = pd.DataFrame({"date": [W[0]], "available_from": [W[0] + timedelta(days=5)], "timing_label": [""]})
    f = loader.DnavFile("f", "t", W[0] + timedelta(days=5), W[0], 1, None)
    assert v.check_guard(av, [f]) == (W[0], W[0] + timedelta(days=5), W[0] + timedelta(days=5))
    early = loader.DnavFile("f", "t", W[0] + timedelta(days=4), W[0], 1, None)
    with pytest.raises(DataError, match="after the files' release"):
        v.check_guard(av, [f, early])


# ---- revision check (A132 D1, D3)

def _t4(issue_date, week, crude, spr=600, gas=200):
    return loader.Table4("wpsr_issue_x_table4.csv", issue_date, week, week - timedelta(days=7),
                         {"Commercial (Excluding SPR)": crude, "SPR": spr, "Total Motor Gasoline": gas}, {})


def _rev_wide(weeks, crude, lease):
    return pd.DataFrame({"WCESTUS1": crude, "W_EPC0_SAX_NUS_MBBL": lease, "WCSSTUS1": 600,
                         "WGTSTUS1": 200}, index=weeks).astype("Int64")


def test_revision_match_and_explained_by_lease_definition():
    w1, w2 = date(2015, 1, 2), date(2017, 12, 29)
    wide = _rev_wide([w1, w2], [300, 400], [330, None])
    idx = [_issue(date(2015, 1, 7), w1), _issue(date(2018, 1, 4), w2)]
    rows = v.revision_check([_t4(date(2015, 1, 7), w1, 330), _t4(date(2018, 1, 4), w2, 400)], idx, wide, CFG)
    assert [r.status for r in rows] == ["explained: lease_stocks", "match", "match",
                                        "match", "match", "match"]


def test_revision_same_gap_after_cutoff_or_other_row_stops():
    w = date(2016, 10, 7)
    wide = _rev_wide([w], [300], [330])
    idx = [_issue(date(2016, 10, 12), w)]
    with pytest.raises(DataError, match="unexplained"):
        v.revision_check([_t4(date(2016, 10, 12), w, 330)], idx, wide, CFG)  # after 2016-09-30
    w1 = date(2015, 1, 2)
    wide = _rev_wide([w1], [300], [330])
    with pytest.raises(DataError, match="SPR"):
        v.revision_check([_t4(date(2015, 1, 7), w1, 300, spr=601)], [_issue(date(2015, 1, 7), w1)], wide, CFG)


def test_revision_blank_explaining_series_stops_cleanly():
    w1 = date(2015, 1, 2)
    wide = _rev_wide([w1], [300], [None])
    with pytest.raises(DataError, match="cannot be checked"):
        v.revision_check([_t4(date(2015, 1, 7), w1, 330)], [_issue(date(2015, 1, 7), w1)], wide, CFG)
    wide = _rev_wide([w1], [300], [331])
    with pytest.raises(DataError, match="equals neither"):
        v.revision_check([_t4(date(2015, 1, 7), w1, 330)], [_issue(date(2015, 1, 7), w1)], wide, CFG)


def test_revision_file_date_checked_through_index():
    w1 = date(2015, 1, 2)
    wide = _rev_wide([w1], [300], [300])
    with pytest.raises(DataError, match="not in the index"):
        v.revision_check([_t4(date(2015, 1, 8), w1, 300)], [_issue(date(2015, 1, 7), w1)], wide, CFG)
    with pytest.raises(DataError, match="the index gives"):
        v.revision_check([_t4(date(2015, 1, 7), w1, 300)],
                         [_issue(date(2015, 1, 7), w1 - timedelta(days=7))], wide, CFG)


# ---- known issues

KI = CFG["wpsr"]["known_issues"]
PARTS_OLD = KI["break_2015"]["common_parts"]


def _ki_wide():
    """SYNTHETIC weeks 2014-12-26 .. 2016-10-07 satisfying all three label checks."""
    weeks = [date(2014, 12, 26), date(2015, 1, 2), date(2016, 9, 23), date(2016, 9, 30), date(2016, 10, 7)]
    cols = {c: [10] * 5 for c in PARTS_OLD}
    cols["W_EPLLPZ_SAE_NUS_MBBL"] = [12, 12, 12, 12, None]  # ends 2016-09-30 here
    cols["WPRSTUS1"] = [None, 11, 11, 11, 11]
    n = len(PARTS_OLD) * 10
    cols["WTESTUS1"] = [n + 12, n + 11, n + 11, n + 11 - 500, n + 11]
    cols["W_EPC0_SAX_NUS_MBBL"] = [30, 30, 30, 30, None]
    for c in ["WCRSTUS1", "WCESTP11", "WCESTP21", "WCESTP31", "WCESTP41", "WCESTP51", "WTTSTUS1",
              "DERIVED_TOTAL_PRODUCTS"]:
        cols[c] = [1] * 5
    return pd.DataFrame(cols, index=weeks).astype("Int64")


def _ki(**over):
    ki = copy.deepcopy(KI)
    ki["totals_2016"]["gap"] = 500
    ki["propylene_terminals"]["until"] = date(2016, 9, 30)
    for k, val in over.items():
        sec, key = k.split("__")
        ki[sec][key] = val
    return ki


def _ids(label):
    return [x.split(" ")[0] for x in label.split(" | ")]


def test_known_issue_label_sets_exact_per_week():
    by = {(r.series_id, r.date): _ids(r.known_issue) for r in v.known_issue_labels(_ki_wide(), _ki()).itertuples()}
    d = [date(2014, 12, 26), date(2015, 1, 2), date(2016, 9, 23), date(2016, 9, 30), date(2016, 10, 7)]
    assert [by.get(("WTESTUS1", x)) for x in d] == [
        ["break_2015", "lease_stocks"], ["lease_stocks", "propylene_terminals"],
        ["lease_stocks", "propylene_terminals"], ["lease_stocks", "propylene_terminals", "totals_2016"], None]
    assert [by.get(("DERIVED_TOTAL_PRODUCTS", x)) for x in d] == [
        ["break_2015"], ["propylene_terminals"], ["propylene_terminals"],
        ["propylene_terminals", "totals_2016"], None]
    assert [by.get(("WPRSTUS1", x)) for x in d] == [None, ["propylene_terminals"], ["propylene_terminals"],
                                                   ["propylene_terminals"], None]
    assert [by.get(("WCESTUS1", x)) for x in d] == [["lease_stocks"]] * 4 + [None]
    assert not any(k[0] in ("WCSSTUS1", "W_EPC0_SAX_YCUOK_MBBL", "WGTSTUS1") for k in by)


def test_known_issue_labels_rows_and_format():
    lab = v.known_issue_labels(_ki_wide(), _ki())
    by = {(r.series_id, r.date): r.known_issue for r in lab.itertuples()}
    assert by[("WCESTUS1", date(2016, 9, 30))].startswith("lease_stocks (2016-09-30): as published included")
    assert ("WCESTUS1", date(2016, 10, 7)) not in by
    assert ("W_EPC0_SAX_YCUOK_MBBL", date(2015, 1, 2)) not in by  # Cushing is not labelled
    assert by[("DERIVED_TOTAL_PRODUCTS", date(2014, 12, 26))].startswith("break_2015 (2015-01-02)")
    assert by[("DERIVED_TOTAL_PRODUCTS", date(2015, 1, 2))].startswith("propylene_terminals")
    assert "break_2015" not in by[("DERIVED_TOTAL_PRODUCTS", date(2015, 1, 2))]
    both = by[("WTESTUS1", date(2016, 9, 30))]
    labs = both.split(" | ")
    assert [x.split(" ")[0] for x in labs] == ["lease_stocks", "propylene_terminals", "totals_2016"]
    assert "; affects WTESTUS1, WTTSTUS1, DERIVED_TOTAL_PRODUCTS" in labs[2]
    assert by[("WPRSTUS1", date(2015, 1, 2))].startswith("propylene_terminals (2015-01-02): as published included propylene")
    assert ("WPRSTUS1", date(2014, 12, 26)) not in by  # no value before 2015, nothing labelled


@pytest.mark.parametrize("over, match", [
    ({"lease_stocks__until": date(2016, 9, 23)}, "lease_stocks"),
    ({"totals_2016__gap": 501}, "totals_2016"),
    ({"break_2015__sum_tolerance": -1}, "break_2015"),
    ({"propylene_terminals__until": date(2016, 9, 23)}, "propylene_terminals"),
])
def test_known_issue_that_stops_matching_stops(over, match):
    with pytest.raises(DataError, match=match):
        v.known_issue_labels(_ki_wide(), _ki(**over))


def test_notes_quotes_must_be_in_text():
    assert v.check_notes("Data may not add\n to total.", ["Data may not add to total."])
    with pytest.raises(DataError, match="not found"):
        v.check_notes("Other text.", ["Data may not add to total."])


# ---- definition switches located between two issues (I1.1b, A141)

SW = {"known_issue": "lease_stocks", "row": "Commercial (Excluding SPR)", "week": date(2016, 9, 30),
      "old_issue": date(2016, 10, 5), "new_issue": date(2016, 10, 13),
      "old_series": "W_EPC0_SAX_NUS_MBBL", "new_series": "WCESTUS1"}
SW_W = [date(2016, 9, 23), date(2016, 9, 30), date(2016, 10, 7)]


def _sw_wide(old=(502, 499, None), new=(472, 469, 473)):
    """SYNTHETIC: old-definition series ends on the switch week; restated series runs on."""
    return pd.DataFrame({"W_EPC0_SAX_NUS_MBBL": list(old), "WCESTUS1": list(new)},
                        index=SW_W).astype("Int64")


def _sw_t4(issue, week, latest, previous):
    row = SW["row"]
    return loader.Table4(f"wpsr_issue_{issue}_table4.csv", issue, week, week - timedelta(days=7),
                         {row: latest}, {row: previous})


def _sw_inputs(old_latest=499, old_prev=502, new_prev=469, new_latest=473):
    t4s = [_sw_t4(SW["old_issue"], SW_W[1], old_latest, old_prev),
           _sw_t4(SW["new_issue"], SW_W[2], new_latest, new_prev)]
    idx = [_issue(SW["old_issue"], SW_W[1]), _issue(SW["new_issue"], SW_W[2])]
    return t4s, idx


def test_switch_located_between_consecutive_issues():
    t4s, idx = _sw_inputs()
    (r,) = v.switch_check(t4s, idx, _sw_wide(), [SW], KI)
    assert (r.known_issue, r.week, r.old_issue, r.new_issue) == ("lease_stocks", SW_W[1], SW["old_issue"], SW["new_issue"])
    assert (r.printed_old, r.printed_new, r.restatement) == (499, 469, 30)
    assert (r.old_previous, r.new_latest_week, r.new_latest) == (502, SW_W[2], 473)


@pytest.mark.parametrize("kw, match", [
    ({"old_latest": 469}, "old definition"),     # earlier issue already on the new basis
    ({"old_prev": 472}, "old definition"),       # its previous week not on the old basis
    ({"new_prev": 499}, "restated"),             # later issue did not restate the switch week
    ({"new_latest": 474}, "restated"),           # later issue's own week not today's series
])
def test_switch_value_not_on_expected_basis_stops(kw, match):
    t4s, idx = _sw_inputs(**kw)
    with pytest.raises(DataError, match=match):
        v.switch_check(t4s, idx, _sw_wide(), [SW], KI)


def test_switch_structure_problems_stop():
    t4s, idx = _sw_inputs()
    with pytest.raises(DataError, match="no issue file"):
        v.switch_check(t4s[:1], idx, _sw_wide(), [SW], KI)
    between = idx + [_issue(date(2016, 10, 12), SW_W[2])]
    with pytest.raises(DataError, match="not consecutive"):
        v.switch_check(t4s, between, _sw_wide(), [SW], KI)
    with pytest.raises(DataError, match="does not end"):
        v.switch_check(t4s, idx, _sw_wide(old=(502, 499, 470)), [SW], KI)
    with pytest.raises(DataError, match="no visible switch"):
        v.switch_check(*_sw_inputs(old_latest=469, old_prev=472), _sw_wide(old=(472, 469, None)), [SW], KI)
    other = dict(SW, week=date(2016, 9, 23))
    with pytest.raises(DataError, match="last labelled week"):
        v.switch_check(t4s, idx, _sw_wide(), [other], KI)


def test_switch_config_entries_match_known_issues():
    sw = {s["known_issue"]: s for s in CFG["wpsr"]["switch"]}
    assert set(sw) == {"lease_stocks", "propylene_terminals"}
    assert sw["lease_stocks"]["week"] == KI["lease_stocks"]["until"]
    assert sw["propylene_terminals"]["week"] == KI["propylene_terminals"]["until"]
    assert sw["propylene_terminals"]["old_series"] == KI["propylene_terminals"]["old_series"]
    assert sw["lease_stocks"]["old_series"] == KI["lease_stocks"]["lease_series"]


def test_switch_weeks_index_and_blank_value_stop():
    # reviewer round 1 (A141): every stop rule of the switch check has a test
    t4s, idx = _sw_inputs()
    early = [_sw_t4(SW["old_issue"], SW_W[0], 499, 502), t4s[1]]
    with pytest.raises(DataError, match="issue weeks"):
        v.switch_check(early, idx, _sw_wide(), [SW], KI)        # old issue's latest week not the switch week
    late = [t4s[0], _sw_t4(SW["new_issue"], SW_W[2] + timedelta(days=7), 473, 469)]
    with pytest.raises(DataError, match="issue weeks"):
        v.switch_check(late, idx, _sw_wide(), [SW], KI)         # new issue's previous week not the switch week
    with pytest.raises(DataError, match="not in the index"):
        v.switch_check(t4s, idx[:1], _sw_wide(), [SW], KI)
    with pytest.raises(DataError, match="has no value"):
        v.switch_check(t4s, idx, _sw_wide(new=(472, 469, None)), [SW], KI)
    with pytest.raises(DataError, match="unknown known issue"):
        v.switch_check(t4s, idx, _sw_wide(), [dict(SW, known_issue="no_such")], KI)
