"""H2: the key tables and the "In the top or bottom tenth of their last five years" list on the
Details pages (block h, A140 Q3-Q6, additions a and b).

SYNTHETIC files: conftest.py's processed folder (futures as of 10 Mar 2026, positioning as of
3 Mar 2026) plus, here, one small file per source with the real files' column names. Every value
is invented and easy to check by hand; rows on earlier dates and expanding-window rows are noise
that must never be shown.
"""
import html
import re
from datetime import date

import pytest

from crude_dashboard.dashboard import build, detail, layout, notes, page, render, summary

from .conftest import EXTREMITY_COLUMNS, PERCENTILE_COLUMNS, write_rows
from .test_render_d6 import visible

TODAY = date(2026, 3, 12)
F, F_PREV = "2026-03-10", "2026-03-09"
P = "2026-03-03"
BASES = {"1w": "2026-02-24", "4w": "2026-02-03", "13w": "2025-12-02", "26w": "2025-09-02"}
GROUPS = ["prod_merc", "swap", "m_money", "other_rept", "nonrept"]

CURVE_COLUMNS = ["date", "pair", "near_rank", "far_rank", "ticker_near", "ticker_far", "spread_usd_bbl", "px_m1",
                 "spread_pct_m1", "price_available_from", "known_issue"]
MOMENTUM_COLUMNS = ["date", "pair", "horizon_days", "base_date", "chg_usd_bbl", "px_m1_base", "chg_pct_m1",
                    "n_prior_expanding", "percentile_expanding", "zscore_expanding", "n_prior_rolling",
                    "percentile_rolling", "zscore_rolling", "price_available_from"]
CURVATURE_COLUMNS = ["date", "butterfly", "ticker_a", "ticker_b", "ticker_c", "fly_usd_bbl", "px_m1", "fly_pct_m1",
                     "n_prior_expanding", "percentile_expanding", "zscore_expanding", "n_prior_rolling",
                     "percentile_rolling", "zscore_rolling", "flag_expanding", "flag_rolling", "dashboard_flag",
                     "price_available_from", "known_issue"]
PRICE_COLUMNS = ["date", "series", "horizon_days", "base_date", "ret_log_pct", "n_prior_expanding",
                 "percentile_expanding", "zscore_expanding", "n_prior_rolling", "percentile_rolling", "zscore_rolling",
                 "price_available_from"]

# SYNTHETIC: (pair, $/bbl, % of M1, rolling percentile)
SPREADS = [("M1-M2", "1.25", "1.5", "0.8957"), ("M1-M3", "2.0", "2.5", "0.9"), ("M1-M6", "12.5", "15.0", "0.95"),
           ("M1-M12", "20.0", "24.0", "0.1049"), ("M6-M12", "-7.5", "-9.0", "0.5")]
# SYNTHETIC: (pair, horizon, base date, change $/bbl, rolling percentile)
MOMENTUM = [(pair, h, base, chg, pct) for pair, row in (
    ("M1-M2", (("0.25", "0.5"), ("-0.75", "0.9043"), ("1.5", "0.5"))),
    ("M1-M3", (("0.1", "0.5"), ("0.2", "0.5"), ("0.3", "0.5"))),
    ("M1-M6", (("-1.25", "0.5"), ("0.5", "0.05"), ("3.0", "0.5"))),
    ("M1-M12", (("0.004", "0.5"), ("-2.0", "0.5"), ("4.0", "0.5"))),
    ("M6-M12", (("0.0", "0.5"), ("1.0", "0.5"), ("-3.25", "0.5"))))
    for (h, base), (chg, pct) in zip((("5", "2026-03-03"), ("20", "2026-02-10"), ("60", "2025-12-15")), row)]


def futures_files(d):
    def noise(r, date_col="date"):
        return {**r, date_col: F_PREV}
    curve = [{"date": F, "pair": p, "near_rank": "1", "far_rank": "2", "ticker_near": "COK26", "ticker_far": "COM26",
              "spread_usd_bbl": v, "px_m1": "80.0", "spread_pct_m1": pc, "price_available_from": "2026-03-11",
              "known_issue": ""} for p, v, pc, _ in SPREADS]
    write_rows(d / "futures_curve_shape.csv", CURVE_COLUMNS, [noise(r) for r in curve] + curve)
    ext = []
    for day_, af in ((F_PREV, "2026-03-10"), (F, "2026-03-11")):
        for p, _, pc, pct in SPREADS:
            for w in ("expanding", "rolling"):
                if day_ == F and w == "rolling":
                    q = pct
                elif day_ == F_PREV and (p, w) == ("M1-M6", "rolling"):
                    q = "0.85"  # the card's previous reading (conftest extremity_rows)
                else:
                    q = "0.01"  # noise at a band: never listed
                ext.append({"date": day_, "pair": p, "window": w, "value": pc, "n_prior": "1260", "percentile": q,
                            "zscore": "1.0", "price_available_from": af})
    write_rows(d / "futures_extremity.csv", EXTREMITY_COLUMNS, ext)
    mom = [{"date": F, "pair": p, "horizon_days": h, "base_date": b, "chg_usd_bbl": c, "px_m1_base": "80",
            "chg_pct_m1": "0.1", "n_prior_expanding": "3000", "percentile_expanding": "0.01", "zscore_expanding": "0",
            "n_prior_rolling": "1260", "percentile_rolling": q, "zscore_rolling": "0",
            "price_available_from": "2026-03-11"} for p, h, b, c, q in MOMENTUM]
    write_rows(d / "futures_spread_momentum.csv", MOMENTUM_COLUMNS,
               [noise({**r, "percentile_rolling": "0.99"}) for r in mom] + mom)
    fly = {"date": F, "butterfly": "M1-2M2+M3", "ticker_a": "a", "ticker_b": "b", "ticker_c": "c", "fly_usd_bbl": "0.3",
           "px_m1": "80", "fly_pct_m1": "0.375", "n_prior_expanding": "3000", "percentile_expanding": "0.99",
           "zscore_expanding": "2", "n_prior_rolling": "1260", "percentile_rolling": "0.5", "zscore_rolling": "0",
           "flag_expanding": "unusual: high", "flag_rolling": "", "dashboard_flag": "", "price_available_from": "x",
           "known_issue": ""}
    write_rows(d / "futures_curvature.csv", CURVATURE_COLUMNS, [fly])
    px = [{"date": F, "series": "M1", "horizon_days": h, "base_date": "2026-03-03", "ret_log_pct": r,
           "n_prior_expanding": "3000", "percentile_expanding": "0.5", "zscore_expanding": "0",
           "n_prior_rolling": "1260", "percentile_rolling": q, "zscore_rolling": "0", "price_available_from": "x"}
          for h, r, q in (("5", "-4.5", "0.0951"), ("20", "2.0", "0.5"), ("60", "", ""))]  # 60-day: no percentile yet
    write_rows(d / "futures_price_momentum.csv", PRICE_COLUMNS, px)


# SYNTHETIC positioning: net % of open interest by group, now and at each base week
NET = {"prod_merc": [-20.0, -18.5, -15.25, -12.0, -22.0], "swap": [12.0, 11.75, 10.5, 12.5, 10.75],
       "m_money": [6.25, 7.0, 7.75, 9.5, 11.25], "other_rept": [1.5, -1.0, -5.25, -10.75, -1.25],
       "nonrept": [0.25, 0.75, 2.25, 0.75, 1.25]}
OI = [2000000, 2100000, 2250000, 2200000, 2400000]


def positioning_files(d, chg_offset=0.0):
    cols = ["as_of_date", "available_from", "open_interest"] + [f"{g}_net" for g in GROUPS]
    cols += [f"pct_oi_{g}_net" for g in GROUPS]
    for n in BASES:
        cols += [f"base_date_{n}", f"span_days_{n}", f"chg_{n}_open_interest"] + [f"chg_{n}_pct_oi_{g}_net" for g in GROUPS]
    cols.append("known_issue")
    rows = []
    for i, d_ in enumerate([P] + list(BASES.values())):
        r = {c: "" for c in cols}
        r.update({"as_of_date": d_, "available_from": "x", "open_interest": str(OI[i])})
        for g in GROUPS:
            r[f"{g}_net"] = "100"
            r[f"pct_oi_{g}_net"] = repr(NET[g][i])
        rows.append(r)
    now = rows[0]
    for j, (n, base) in enumerate(BASES.items(), start=1):
        now[f"base_date_{n}"], now[f"span_days_{n}"] = base, "7"
        now[f"chg_{n}_open_interest"] = str(OI[0] - OI[j])
        for g in GROUPS:
            now[f"chg_{n}_pct_oi_{g}_net"] = repr(NET[g][0] - NET[g][j] + chg_offset)
    write_rows(d / "positioning_futonly_weekly.csv", cols, rows[::-1])
    pct = {("open_interest", "0"): "0.5", ("open_interest", "1"): "0.02", ("m_money_net", "0"): "0.95",
           ("pct_oi_prod_merc_net", "0"): "0.03", ("pct_oi_swap_net", "0"): "0.6", ("pct_oi_m_money_net", "0"): "0.5",
           ("pct_oi_other_rept_net", "0"): "1.0", ("pct_oi_nonrept_net", "0"): "0.4",
           ("pct_oi_nonrept_long", "0"): "0.1"}  # exactly at the bands: counted (inclusive)
    out = []
    for d_, af in (("2026-02-24", "2026-03-02"), (P, "2026-03-09")):
        for (m, h), q in pct.items():
            for w in ("expanding", "rolling260"):
                if w == "rolling260" and d_ == P:
                    v = q
                elif (m, h, w) == ("pct_oi_m_money_net", "0", "rolling260"):
                    v = "0.5"  # the card's previous reading
                else:
                    v = "0.001"  # noise at a band: never listed
                out.append({"as_of_date": d_, "available_from": af, "measure": m, "horizon": h, "window": w,
                            "value": "1.5" if m.startswith("pct_oi") else "-150000.0", "n_prior": "260",
                            "percentile": v, "zscore": "0", "known_issue": ""})
    write_rows(d / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS, out)


@pytest.fixture
def h2(processed):
    futures_files(processed)
    positioning_files(processed)
    return processed


def built(folder, cfg, today=TODAY):
    p = page.build_page(folder, cfg, today)
    return p, summary.build_summaries(folder, cfg, p)


def tables(doc):
    return [[[html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<t[hd]>(.*?)</t[hd]>", tr, re.S)]
             for tr in re.findall(r"<tr>(.*?)</tr>", t, re.S)]
            for t in re.findall(r"<table>(.*?)</table>", doc, re.S)]


# --- percentile display near band edges (addition b, A140) ---------------------------

@pytest.mark.parametrize("x, shown", [(0.8957, "0.896"), (0.1049, "0.105"), (0.0951, "0.095"), (0.9043, "0.904"),
                                      (0.89996, "0.89996"), (0.10004, "0.10004"), (0.1, "0.10"), (0.9, "0.90"),
                                      (0.95, "0.95"), (0.05, "0.05"), (0.5, "0.50"), (0.0, "0.00"), (1.0, "1.00"),
                                      (0.8712301587301587, "0.87"), (0.0056, "0.01"), (0.9049, "0.905")])
def test_percentile_display(cfg, x, shown):
    assert summary.fmt_band(x, cfg) == shown


def test_percentile_display_never_lands_on_or_across_a_band(cfg):
    lo, hi = 0.10, 0.90
    for i in range(0, 100001, 7):
        x = i / 100000
        v = float(summary.fmt_band(x, cfg))
        side = lambda y: "low" if y <= lo else "high" if y >= hi else "none"  # noqa: E731
        assert side(v) == side(x), x
        assert v not in (lo, hi) or x in (lo, hi), x


# --- futures key table ---------------------------------------------------------------

def test_futures_key_table(h2, cfg):
    _, s = built(h2, cfg)
    t = s["futures"].key_table
    assert t.title == "Key spreads on 10 Mar 2026"
    assert t.header == ("Spread", "$/bbl", "% of M1", "Rolling percentile", "5-day change, $/bbl",
                        "20-day change, $/bbl", "60-day change, $/bbl")
    assert t.rows == (("M1-M2", "+1.25", "+1.50", "0.896", "+0.25", "-0.75", "+1.50"),
                      ("M1-M6", "+12.50", "+15.00", "0.95", "-1.25", "+0.50", "+3.00"),
                      ("M1-M12", "+20.00", "+24.00", "0.105", "+0.004", "-2.00", "+4.00"),
                      ("M6-M12", "-7.50", "-9.00", "0.50", "+0.00", "+1.00", "-3.25"))
    assert t.problems == ()
    assert t.notes == ("$/bbl, % of M1 and the rolling percentile (ranked as a share of the front-month price, last "
                       "5 years) use rank-based contracts; the changes use rolled contracts (A67, A74, A88), "
                       "measured from 3 Mar 2026, 10 Feb 2026 and 15 Dec 2025.",)


def test_futures_key_table_missing_row_and_file(h2, cfg):
    rows = (h2 / "futures_curve_shape.csv").read_text().splitlines()
    (h2 / "futures_curve_shape.csv").write_text("\n".join(r for r in rows if "2026-03-10,M6-M12" not in r) + "\n")
    (h2 / "futures_spread_momentum.csv").unlink()
    _, s = built(h2, cfg)
    t = s["futures"].key_table
    assert t.rows[3] == ("M6-M12", "not available", "not available", "0.50", "not available", "not available",
                         "not available")
    assert t.rows[0][1:4] == ("+1.25", "+1.50", "0.896")
    assert t.problems == ("Not available: futures_curve_shape.csv has no row for M6-M12 on 2026-03-10.",
                          "Not available: futures_spread_momentum.csv not found.")
    assert not any("measured from" in n for n in t.notes)  # no base dates without the file


def test_futures_key_table_base_dates_disagree(h2, cfg):
    text = (h2 / "futures_spread_momentum.csv").read_text()
    (h2 / "futures_spread_momentum.csv").write_text(text.replace("2026-03-10,M6-M12,5,2026-03-03",
                                                                 "2026-03-10,M6-M12,5,2026-03-02"))
    _, s = built(h2, cfg)
    t = s["futures"].key_table
    assert "Not available: futures_spread_momentum.csv base dates differ between spreads for the 5-day change." in t.problems
    assert not any("measured from" in n for n in t.notes)


# --- positioning key table -----------------------------------------------------------

def test_positioning_key_table(h2, cfg):
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert t.title == "Net positions on 3 Mar 2026, % of open interest"
    assert t.header == ("Trader group", "Now (3 Mar 2026)", "1 week ago (24 Feb 2026)", "4 weeks ago (3 Feb 2026)",
                        "13 weeks ago (2 Dec 2025)", "26 weeks ago (2 Sep 2025)", "Rolling percentile now")
    assert t.rows == (("Producer/merchant", "-20.00", "-18.50", "-15.25", "-12.00", "-22.00", "0.03"),
                      ("Swap dealers", "12.00", "11.75", "10.50", "12.50", "10.75", "0.60"),
                      ("Managed money", "6.25", "7.00", "7.75", "9.50", "11.25", "0.50"),
                      ("Other reportables", "1.50", "-1.00", "-5.25", "-10.75", "-1.25", "1.00"),
                      ("Non-reportables", "0.25", "0.75", "2.25", "0.75", "1.25", "0.40"),
                      ("Open interest (contracts)", "2,000,000", "2,100,000", "2,250,000", "2,200,000", "2,400,000",
                       "0.50"))
    assert t.problems == ()
    assert t.notes == ("Earlier values are read from the weekly row of each base date (base_date_1w, base_date_4w, "
                       "base_date_13w and base_date_26w in positioning_futonly_weekly.csv), and each is checked to "
                       "equal now minus its change column within 1e-9. Rolling percentile: last 260 weeks.",)


def test_weeks_ago_is_the_base_row_not_arithmetic(h2, cfg):
    """With the tolerance widened to 0.1 and every change column off by 0.05, the check passes and the
    cell shows the base row's own value (7.00), not now minus the change (6.95): read, not computed (Q3)."""
    cfg["summary"]["positioning"]["key_table"]["tolerance"] = 0.1
    positioning_files(h2, chg_offset=0.05)
    _, s = built(h2, cfg)
    assert s["positioning"].key_table.problems == ()
    assert s["positioning"].key_table.rows[2][2:6] == ("7.00", "7.75", "9.50", "11.25")


def test_check_fails_just_past_1e_9(h2, cfg):
    positioning_files(h2, chg_offset=2e-9)
    _, s = built(h2, cfg)
    assert s["positioning"].key_table.rows[0][2] == "not available"


def test_infinite_value_shows_not_available(h2, cfg):
    path = h2 / "futures_price_momentum.csv"
    path.write_text(path.read_text().replace(",5,2026-03-03,-4.5,", ",5,2026-03-03,inf,"))
    _, s = built(h2, cfg)
    assert s["futures"].tenth.lines[-1].rows == (("M1", "5-day change", "not available", "1,260", "0.095"),)


def test_check_passes_within_1e_9(h2, cfg):
    positioning_files(h2, chg_offset=1e-12)
    _, s = built(h2, cfg)
    assert s["positioning"].key_table.problems == ()


def test_failed_check_is_not_available_with_a_problem(h2, cfg):
    positioning_files(h2, chg_offset=1e-6)
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert all(r[2:6] == ("not available",) * 4 for r in t.rows[:5])
    assert t.rows[5][2:6] == ("2,100,000", "2,250,000", "2,200,000", "2,400,000")  # open interest has no offset
    assert len(t.problems) == 20
    assert t.problems[0].startswith("Not available: Producer/merchant 1 week ago: the 24 Feb 2026 row (-18.5) does "
                                    "not equal now minus chg_1w_pct_oi_prod_merc_net (")


def test_missing_base_week_row(h2, cfg):
    rows = (h2 / "positioning_futonly_weekly.csv").read_text().splitlines()
    (h2 / "positioning_futonly_weekly.csv").write_text("\n".join(r for r in rows if not r.startswith("2026-02-03"))
                                                        + "\n")
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert [r[3] for r in t.rows] == ["not available"] * 6
    assert [r[2] for r in t.rows][0] == "-18.50"
    assert t.problems == ("Not available: positioning_futonly_weekly.csv has no row for 2026-02-03 "
                          "(base_date_4w, 4 weeks ago).",)


def test_blank_base_date(h2, cfg):
    text = (h2 / "positioning_futonly_weekly.csv").read_text()
    (h2 / "positioning_futonly_weekly.csv").write_text(text.replace(",2025-09-02,7,", ",,,"))
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert t.header[5] == "26 weeks ago (not available)"
    assert [r[5] for r in t.rows] == ["not available"] * 6
    assert "Not available: positioning_futonly_weekly.csv base_date_26w is blank on 2026-03-03." in t.problems


def test_missing_percentiles_file(h2, cfg):
    (h2 / "positioning_futonly_percentiles.csv").unlink()
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert [r[6] for r in t.rows] == ["not available"] * 6
    assert "Not available: positioning_futonly_percentiles.csv not found." in t.problems


# --- the top or bottom tenth list ----------------------------------------------------

def test_futures_tenth_list(h2, cfg):
    _, s = built(h2, cfg)
    t = s["futures"].tenth
    assert t.title == "In the top or bottom tenth of their last five years"
    assert t.intro == ("5 of the 23 rolling percentiles for 10 Mar 2026 are at or below 0.10 or at or above 0.90.")
    assert [x.text for x in t.lines] == [
        "Spread levels (% of M1): 2 of 5 (2 in the top tenth, 0 in the bottom tenth)",
        "Spread changes ($/bbl): 2 of 15 (1 in the top tenth, 1 in the bottom tenth)",
        "Price changes (log %): 1 of 2 (0 in the top tenth, 1 in the bottom tenth)"]
    assert t.lines[1].header == ("Measure", "Horizon", "Value", "Earlier readings", "Rolling percentile")
    assert t.lines[1].rows == (("M1-M2", "20-day change", "-0.75", "1,260", "0.904"),
                               ("M1-M6", "20-day change", "+0.50", "1,260", "0.05"))
    assert t.lines[0].rows == (("M1-M3", "level", "+2.50", "1,260", "0.90"), ("M1-M6", "level", "+15.00", "1,260", "0.95"))
    assert t.lines[2].rows == (("M1", "5-day change", "-4.50", "1,260", "0.095"),)
    assert t.more is None
    assert t.notes == ("Readings built from the same prices or the same positions overlap, so this count overstates "
                       "how many separate things are happening (A103).",
                       "Relative value is not in this list: it has z-scores, not percentiles.")
    assert t.problems == ()


def test_positioning_tenth_list(h2, cfg):
    _, s = built(h2, cfg)
    t = s["positioning"].tenth
    assert t.intro == "5 of the 9 rolling percentiles for 3 Mar 2026 are at or below 0.10 or at or above 0.90."
    assert [x.text for x in t.lines] == [
        "Open interest and raw contract counts, which move with open interest: 2 of 3 (1 in the top tenth, "
        "1 in the bottom tenth)",
        "Producer/merchant, % of open interest: 1 of 1 (0 in the top tenth, 1 in the bottom tenth)",
        "Other reportables, % of open interest: 1 of 1 (1 in the top tenth, 0 in the bottom tenth)",
        "Non-reportables, % of open interest: 1 of 2 (0 in the top tenth, 1 in the bottom tenth)"]
    assert t.lines[3].rows == (("pct_oi_nonrept_long", "level", "+1.50", "260", "0.10"),)
    assert t.lines[0].rows == (("open_interest", "1-week change", "-150,000", "260", "0.02"),
                               ("m_money_net", "level", "-150,000", "260", "0.95"))
    assert t.notes == ("Readings built from the same prices or the same positions overlap, so this count overstates "
                       "how many separate things are happening (A103).",)


def test_every_real_measure_name_falls_in_one_group(cfg):
    groups = cfg["summary"]["positioning"]["tenth"]["sources"][0]["groups"]
    measures = ["open_interest"] + [f"{g}_{s}" for g in GROUPS for s in ("long", "short", "spread", "net")]
    measures += [f"pct_oi_{g}_{s}" for g in GROUPS for s in ("long", "short", "spread", "net")]
    for m in measures:
        hits = [g["name"] for g in groups if summary.matches(m, g["match"])]
        assert len(hits) == 1, (m, hits)


def test_ungrouped_measure_gets_its_own_line(h2, cfg):
    text = (h2 / "positioning_futonly_percentiles.csv").read_text()
    (h2 / "positioning_futonly_percentiles.csv").write_text(
        text + f"{P},2026-03-09,new_measure,0,rolling260,1.0,260,0.99,0,\n")
    _, s = built(h2, cfg)
    assert s["positioning"].tenth.lines[-1].text == "Not in a group: 1 of 1 (1 in the top tenth, 0 in the bottom tenth)"


def test_cap_at_ten_lines_counts_the_rest(h2, cfg):
    src = cfg["summary"]["positioning"]["tenth"]["sources"][0]
    measures = [f"m{i:02d}" for i in range(13)]
    src["groups"] = [{"name": f"Group {m}", "match": [m]} for m in measures]
    rows = [{"as_of_date": P, "available_from": "x", "measure": m, "horizon": h, "window": "rolling260", "value": "1",
             "n_prior": "260", "percentile": "0.99", "zscore": "0", "known_issue": ""}
            for m in measures for h in (("0", "1") if m == "m12" else ("0",))]
    write_rows(h2 / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS, rows)
    _, s = built(h2, cfg)
    t = s["positioning"].tenth
    assert [x.text.split(":")[0] for x in t.lines] == [f"Group m{i:02d}" for i in range(10)]
    assert t.more == "And 4 more measures in 3 more groups, all in the sections below."


def test_no_measure_at_a_band(h2, cfg):
    write_rows(h2 / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS,
               [{"as_of_date": P, "available_from": "x", "measure": "pct_oi_m_money_net", "horizon": "0",
                 "window": "rolling260", "value": "1", "n_prior": "260", "percentile": "0.5", "zscore": "0",
                 "known_issue": ""}])
    _, s = built(h2, cfg)
    t = s["positioning"].tenth
    assert t.intro == "0 of the 1 rolling percentiles for 3 Mar 2026 are at or below 0.10 or at or above 0.90."
    assert t.lines == ()


def test_tenth_list_missing_source(h2, cfg):
    (h2 / "futures_price_momentum.csv").unlink()
    _, s = built(h2, cfg)
    t = s["futures"].tenth
    assert t.problems == ("Not available: futures_price_momentum.csv not found.",)
    assert t.intro.startswith("4 of the 21 rolling percentiles")
    assert [x.text.split(":")[0] for x in t.lines] == ["Spread levels (% of M1)", "Spread changes ($/bbl)"]


def test_no_card_date_means_not_available(tmp_path, cfg):
    empty = tmp_path / "p"
    empty.mkdir()
    _, s = built(empty, cfg)
    for key in ("futures", "positioning"):
        assert s[key].key_table.rows == () and s[key].tenth.lines == ()
        assert s[key].key_table.problems == (f"Not available: the {key} card has no as-of date.",)
        assert s[key].tenth.problems == (f"Not available: the {key} card has no as-of date.",)


def test_duplicate_base_row(h2, cfg):
    path = h2 / "positioning_futonly_weekly.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines + [r for r in lines if r.startswith("2026-02-24")]) + "\n")
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert [r[2] for r in t.rows] == ["not available"] * 6
    assert t.problems == ("Not available: positioning_futonly_weekly.csv has 2 rows for 2026-02-24 "
                          "(base_date_1w, 1 week ago).",)


def test_duplicate_now_row(h2, cfg):
    path = h2 / "positioning_futonly_weekly.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines + [r for r in lines if r.startswith(P)]) + "\n")
    _, s = built(h2, cfg)
    t = s["positioning"].key_table
    assert all(r[1:6] == ("not available",) * 5 for r in t.rows)
    assert t.problems[0] == "Not available: positioning_futonly_weekly.csv has 2 rows for 2026-03-03."


def test_duplicate_rows_are_not_counted_in_the_tenth_list(h2, cfg):
    path = h2 / "futures_spread_momentum.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines + [r for r in lines if r.startswith(f"{F},M1-M6,20,")]) + "\n")
    _, s = built(h2, cfg)
    t = s["futures"].tenth
    assert t.problems == ("Not available: futures_spread_momentum.csv has 2 rows for M1-M6 20-day change on "
                          "2026-03-10; not counted.",)
    assert t.lines[1].text == "Spread changes ($/bbl): 1 of 14 (1 in the top tenth, 0 in the bottom tenth)"
    assert t.intro.startswith("4 of the 22 rolling percentiles")


def test_a_base_date_with_a_listed_word_is_masked_not_a_build_failure(h2, tmp_path):
    path = h2 / "positioning_futonly_weekly.csv"
    path.write_text(path.read_text().replace(",2025-09-02,7,", ",bullish,7,"))
    out = tmp_path / "dash"
    assert build.main(["--processed", str(h2), "--out", str(out), "--today", "2026-03-12"]) == 0
    assert "Not available: positioning_futonly_weekly.csv base_date_26w &#x27;bullish&#x27; is not a date." in \
        (out / "positioning.html").read_text()


# --- on the page ---------------------------------------------------------------------

def pages(folder, cfg):
    p = page.build_page(folder, cfg, TODAY)
    ds = detail.build_details(folder, cfg, p)
    return render.render_all(p, ds, cfg, summary.build_summaries(folder, cfg, p))


def test_page_shows_table_then_list_above_the_closed_sections(h2, cfg):
    out = pages(h2, cfg)
    for key in ("futures", "positioning"):
        doc = out[f"{key}.html"]
        i_table = doc.index('<section class="key-table">')
        i_list = doc.index('<section class="tenth">')
        i_closed = doc.index('<details class="section">')
        assert doc.index("<h1>") < i_table < i_list < i_closed
    t = tables(out["positioning.html"].split('<section class="tenth">')[0])[0]
    assert t[0][0] == "Trader group" and t[6] == ["Open interest (contracts)", "2,000,000", "2,100,000", "2,250,000",
                                                  "2,200,000", "2,400,000", "0.50"]


def test_page_list_lines_open_to_their_rows(h2, cfg):
    doc = pages(h2, cfg)["futures.html"]
    part = doc.split('<section class="tenth">')[1].split("</section>")[0]
    lines = re.findall(r'<details class="tenth-line">\s*<summary>(.*?)</summary>(.*?)</details>', part, re.S)
    assert [html.unescape(s) for s, _ in lines][0] == "Spread levels (% of M1): 2 of 5 (2 in the top tenth, 0 in the bottom tenth)"
    assert tables(lines[1][1])[0][1:] == [["M1-M2", "20-day change", "-0.75", "1,260", "0.904"],
                                          ["M1-M6", "20-day change", "+0.50", "1,260", "0.05"]]
    text = visible(part)
    assert "overstates how many separate things are happening (A103)" in text
    assert " open" not in "".join(re.findall(r"<details[^>]*>", doc))


def test_page_shows_problems(h2, cfg):
    (h2 / "futures_spread_momentum.csv").unlink()
    doc = pages(h2, cfg)["futures.html"]
    assert '<p class="problem">Not available: futures_spread_momentum.csv not found.</p>' in doc


def test_values_are_escaped(h2, cfg):
    text = (h2 / "futures_curve_shape.csv").read_text()
    (h2 / "futures_curve_shape.csv").write_text(text.replace("M1-M2", "M1<b>M2"))
    cfg["summary"]["futures"]["key_table"]["pairs"][0] = "M1<b>M2"
    doc = pages(h2, cfg)["futures.html"]
    assert "<td>M1&lt;b&gt;M2</td>" in doc and "<td>M1<b>M2</td>" not in doc


def test_build_writes_the_summaries_and_index_is_unchanged(h2, tmp_path, cfg):
    out = tmp_path / "dash"
    assert build.main(["--processed", str(h2), "--out", str(out), "--today", "2026-03-12"]) == 0
    assert '<section class="key-table">' in (out / "futures.html").read_text()
    p = page.build_page(h2, cfg, TODAY)
    assert (out / "index.html").read_text() == render.index_html(p, cfg)
    assert "key-table" not in (out / "index.html").read_text()


def test_layout_blocks_name_no_indicator():
    from pathlib import Path
    src = Path(layout.__file__).read_text()
    assert "def key_table_block" in src and "def tenth_block" in src
    for word in ("futures", "positioning", "inventory", "M1-M6", "m_money"):
        assert word not in src, word


# --- the word scan -------------------------------------------------------------------

def test_summaries_scan_clean(h2, cfg):
    _, s = built(h2, cfg)
    assert notes.scan_summaries(s) == []


@pytest.mark.parametrize("path", [("futures", "key_table", "title"), ("positioning", "key_table", "note"),
                                  ("futures", "tenth", "extra_notes", 0), ("positioning", "tenth", "sources", 0,
                                                                           "groups", 1, "name")])
def test_summary_texts_are_scanned(h2, cfg, path):
    node = cfg["summary"]
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = "A bullish " + str(node[path[-1]])
    _, s = built(h2, cfg)
    assert any("bullish" in h.lower() for h in notes.scan_summaries(s)), path


def test_scan_covers_the_overlap_line(h2, cfg):
    cfg["summary"]["overlap_note"] = "These signals overlap."
    _, s = built(h2, cfg)
    assert any("signal" in h for h in notes.scan_summaries(s))


def test_build_refuses_a_listed_word_in_a_summary(h2, tmp_path, monkeypatch, capsys):
    from crude_dashboard.dashboard import model
    bad = model.load_config()
    bad["summary"]["tenth_title"] = "Bearish extremes"
    monkeypatch.setattr(model, "load_config", lambda path=model.CONFIG_PATH: bad)
    out = tmp_path / "dash"
    assert build.main(["--processed", str(h2), "--out", str(out), "--today", "2026-03-12"]) == 1
    assert "word scan" in capsys.readouterr().err and not out.exists()
