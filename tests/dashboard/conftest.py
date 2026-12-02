"""SYNTHETIC output files for the dashboard page tests.

Each writer copies the real file's header (data/processed/ as built on 18 Nov 2026) and
fills SYNTHETIC values, so the page reads them exactly as it would read the indicators'
outputs. Values are invented and chosen to be easy to check by hand.
"""
import copy
import csv
from pathlib import Path

import pytest

from crude_dashboard.core import paths
from crude_dashboard.dashboard import model

FUTURES_HEADLINE_COLUMNS = [
    "name", "value", "percentile", "change_since_last_period", "flag", "source", "as_of_date",
    "available_from", "frequency", "status", "rank_near", "rank_far", "rank_difference_usd_bbl",
    "base_date", "rolled_near", "rolled_far", "percentile_window", "percentile_expanding",
    "percentile_rolling", "contracts_note", "note"]
ASSESSMENT_COLUMNS = ["date", "assessment", "reading", "value", "percentile", "items", "status", "note",
                      "available_from"]
POSITIONING_HEADLINE_COLUMNS = [
    "name", "value", "percentile", "change_since_last_period", "flag", "source", "as_of_date",
    "available_from", "frequency", "status", "percentile_window", "percentile_expanding",
    "n_prior_expanding", "percentile_rolling260", "n_prior_rolling260", "flag_window", "flag_expanding",
    "flag_rolling260", "known_issue", "prediction", "change_unit"]

FUTURES_HEADLINE = {  # SYNTHETIC
    "name": "futures.m1_m6", "value": "12.5", "percentile": "0.95", "change_since_last_period": "-1.25",
    "flag": "high", "source": "SYNTHETIC pull", "as_of_date": "2026-03-10", "available_from": "2026-03-11",
    "frequency": "daily", "status": "ok", "rank_near": "COK26", "rank_far": "COQ26",
    "rank_difference_usd_bbl": "-1.0", "base_date": "2026-03-03", "rolled_near": "COK26",
    "rolled_far": "COQ26", "percentile_window": "rolling", "percentile_expanding": "0.97",
    "percentile_rolling": "0.95", "contracts_note": "", "note": "SYNTHETIC note"}


def assessment_rows(date="2026-03-10", available_from="2026-03-11", curve="neutral", count="2.0"):  # SYNTHETIC
    return [
        {"date": date, "assessment": "curve state", "reading": curve, "value": "1.5", "percentile": "0.5",
         "items": "M1-M6, 20-day change +0.50 $/bbl since 2026-02-10", "status": "ok",
         "note": "SYNTHETIC curve note", "available_from": available_from},
        {"date": date, "assessment": "relative value", "reading": "dislocations", "value": count,
         "percentile": "", "items": "A unusual: high (pass); B unusual: low (fails liquidity)", "status": "ok",
         "note": "SYNTHETIC rv note", "available_from": available_from},
        {"date": date, "assessment": "directional", "reading": "no evidence", "value": "", "percentile": "",
         "items": "H1 not supported", "status": "ok", "note": "SYNTHETIC directional note",
         "available_from": available_from},
    ]


POSITIONING_HEADLINE = {  # SYNTHETIC
    "name": "positioning.pct_oi_m_money_net", "value": "6.25", "percentile": "0.5",
    "change_since_last_period": "-0.75", "flag": "", "source": "SYNTHETIC COT, Managed Money",
    "as_of_date": "2026-03-03", "available_from": "2026-03-09", "frequency": "weekly", "status": "ok",
    "percentile_window": "rolling260", "percentile_expanding": "0.4", "n_prior_expanding": "400",
    "percentile_rolling260": "0.5", "n_prior_rolling260": "260", "flag_window": "rolling260",
    "flag_expanding": "", "flag_rolling260": "", "known_issue": "", "prediction": "not tested for prediction",
    "change_unit": "percentage points of open interest, change over 1 week"}


INVENTORY_HEADLINE_COLUMNS = [  # the real file's header (inventory I2.4, A150)
    "name", "value", "percentile", "change_since_last_period", "flag", "source", "as_of_date",
    "available_from", "frequency", "status", "percentile_window", "percentile_expanding", "percentile_rolling",
    "n_prior_expanding", "n_prior_rolling", "flag_window", "flag_expanding", "flag_rolling", "baseline_years",
    "level", "known_issue", "scope", "evidence_status", "value_unit", "change_unit"]
INVENTORY_HEADLINE = {  # SYNTHETIC
    "name": "inventory.us_crude_seasonal_dev", "value": "-1500.4", "percentile": "0.5",
    "change_since_last_period": "250.0", "flag": "", "source": "SYNTHETIC WPSR", "as_of_date": "2026-03-06",
    "available_from": "2026-03-11", "frequency": "weekly", "status": "ok", "percentile_window": "rolling",
    "percentile_expanding": "0.4", "percentile_rolling": "0.5", "n_prior_expanding": "2000",
    "n_prior_rolling": "260", "flag_window": "rolling", "flag_expanding": "", "flag_rolling": "",
    "baseline_years": "5", "level": "400000.0", "known_issue": "", "scope": "US only",
    "evidence_status": "not tested for prediction", "value_unit": "thousand barrels",
    "change_unit": "thousand barrels, change in the level over 1 week (the weekly build or draw)"}
INV_EXTREMITY_COLUMNS = ["series_id", "data_date", "measure", "window", "value", "percentile", "zscore", "n_prior",
                         "seasonal_baseline", "baseline_years", "baseline_dates", "known_issue"]


def inventory_extremity_rows(prev_pct="0.5", cur_pct="0.5"):  # SYNTHETIC: WCESTUS1 seasonal_dev, 27 Feb and 6 Mar
    rows = []
    for d, pct in (("2026-02-27", prev_pct), ("2026-03-06", cur_pct)):
        for sid in ("WCESTUS1", "WGTSTUS1"):
            for w in ("expanding", "rolling"):
                p = pct if (sid, w) == ("WCESTUS1", "rolling") else "0.99"
                rows.append({"series_id": sid, "data_date": d, "measure": "seasonal_dev", "window": w,
                             "value": "-1500.4", "percentile": p, "zscore": "0.1", "n_prior": "260",
                             "seasonal_baseline": "401500.4", "baseline_years": "5", "baseline_dates": "",
                             "known_issue": ""})
    return rows


EXTREMITY_COLUMNS = ["date", "pair", "window", "value", "n_prior", "percentile", "zscore", "price_available_from"]
PERCENTILE_COLUMNS = ["as_of_date", "available_from", "measure", "horizon", "window", "value", "n_prior",
                      "percentile", "zscore", "known_issue"]


def extremity_rows(prev_pct="0.85", cur_pct="0.95"):  # SYNTHETIC: M1-M6 rolling percentile 9 and 10 Mar
    rows = []
    for d, af, pct in (("2026-03-09", "2026-03-10", prev_pct), ("2026-03-10", "2026-03-11", cur_pct)):
        for pair in ("M1-M2", "M1-M6"):
            for w in ("expanding", "rolling"):
                p = pct if (pair, w) == ("M1-M6", "rolling") else "0.01"  # other rows are noise
                rows.append({"date": d, "pair": pair, "window": w, "value": "10.0", "n_prior": "1260",
                             "percentile": p, "zscore": "1.0", "price_available_from": af})
    return rows


def percentile_rows(prev_pct="0.5", cur_pct="0.5"):  # SYNTHETIC: net % of OI level, rolling260, 24 Feb and 3 Mar
    rows = []
    for d, af, pct in (("2026-02-24", "2026-03-02", prev_pct), ("2026-03-03", "2026-03-09", cur_pct)):
        for measure in ("m_money_net", "pct_oi_m_money_net"):
            for h in ("0", "1"):
                for w in ("expanding", "rolling260"):
                    p = pct if (measure, h, w) == ("pct_oi_m_money_net", "0", "rolling260") else "0.99"
                    rows.append({"as_of_date": d, "available_from": af, "measure": measure, "horizon": h,
                                 "window": w, "value": "6.0", "n_prior": "260", "percentile": p, "zscore": "0.0",
                                 "known_issue": ""})
    return rows


def write_rows(path: Path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


@pytest.fixture
def cfg():
    return copy.deepcopy(model.load_config())


def write_processed(d: Path) -> Path:
    """Writes the SYNTHETIC output files the cards read into folder d (created if absent) and returns it. Used by
    the `processed` fixture and, in a separate process, by tools/build_demo.py (A157)."""
    d.mkdir(parents=True, exist_ok=True)
    write_rows(d / "futures_headline.csv", FUTURES_HEADLINE_COLUMNS, [FUTURES_HEADLINE])
    write_rows(d / "futures_assessments.csv", ASSESSMENT_COLUMNS,
               assessment_rows("2026-03-09", "2026-03-10", curve="tightening", count="1.0") + assessment_rows())
    write_rows(d / "positioning_headline.csv", POSITIONING_HEADLINE_COLUMNS, [POSITIONING_HEADLINE])
    write_rows(d / "futures_extremity.csv", EXTREMITY_COLUMNS, extremity_rows())
    write_rows(d / "positioning_futonly_percentiles.csv", PERCENTILE_COLUMNS, percentile_rows())
    write_rows(d / "inventory_headline.csv", INVENTORY_HEADLINE_COLUMNS, [INVENTORY_HEADLINE])
    write_rows(d / "inventory_extremity.csv", INV_EXTREMITY_COLUMNS, inventory_extremity_rows())
    return d


@pytest.fixture
def processed(tmp_path):
    """A SYNTHETIC data/processed/ folder with the files the cards read (inventory added in I6.1)."""
    return write_processed(tmp_path / "processed")


requires_processed = pytest.mark.skipif(
    not (paths.PROCESSED_DIR / "futures_headline.csv").is_file()
    or not (paths.PROCESSED_DIR / "positioning_headline.csv").is_file(),
    reason="data/processed/ outputs not present (data/ is gitignored)")
