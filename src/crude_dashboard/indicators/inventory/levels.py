"""Inventory level table (I2.1): one long table of every chosen series and a series list.

The series chosen at I1.5 (A146): every WPSR series in config [wpsr.series] plus the derived
US total products, weekly, in thousand barrels as published; and the two JODI regions (OECD
Europe, OECD Asia Oceania), monthly, each the sum of a fixed country set (the region's members
less `excluded`, A146 decision 2), blank in any month where a set member has no number.

Values are text: WPSR whole thousand barrels, JODI sums to 4 decimals (JODI publishes 4).
Nothing is filled: a WPSR week without a value is not a row; a blank JODI month is a row with
an empty value and a label naming the missing members. Every row keeps its labels: the WPSR
known issues and the pre-index timing label (A132 D2); for JODI the Q3 label, the provisional
latest month and the blank reason. Pure functions; build.py validates and writes.
"""
from __future__ import annotations

import calendar
from datetime import date

import pandas as pd

from crude_dashboard.core.errors import DataError

LEVEL_COLUMNS = ["series_id", "data_date", "available_from", "value", "unit", "vintage", "value_basis",
                 "known_issue"]
SERIES_COLUMNS = ["id", "region", "source", "product", "stock_type", "definition", "unit", "frequency",
                  "reporting_note", "first_data_date", "last_data_date", "latest_available_from", "stale_days",
                  "value_basis"]
JODI_PRODUCTS = {"CRUDEOIL": "crude oil", "TOTPRODS": "total oil products"}


def _iso(d) -> str:
    return "" if d is None or pd.isna(d) else pd.Timestamp(d).date().isoformat()


def check_config(cfg: dict) -> None:
    """Every WPSR series has metadata; every JODI set names a known region and members only."""
    L = cfg["levels"]
    want = set(cfg["wpsr"]["series"]) | {cfg["wpsr"]["derived"]["id"]}
    missing = sorted(want - set(L["wpsr"]))
    extra = sorted(set(L["wpsr"]) - want)
    if missing or extra:
        raise DataError(f"[levels.wpsr] must list exactly the WPSR series: missing {missing}, extra {extra}")
    regions = {r["name"]: {m["code"] for m in r["members"]} for r in cfg["jodi"]["region"]}
    for j in L["jodi"]:
        if j["region"] not in regions:
            raise DataError(f"{j['id']}: region {j['region']!r} is not a [[jodi.region]]")
        bad = [e["code"] for e in j["excluded"] if e["code"] not in regions[j["region"]]]
        if bad:
            raise DataError(f"{j['id']}: excluded {bad} are not members of {j['region']}")
        if j["product"] not in cfg["jodi"]["read"].values():
            raise DataError(f"{j['id']}: product {j['product']} is not a read JODI product")


# ---------------------------------------------------------------- WPSR

def wpsr_levels(wide: pd.DataFrame, availability: pd.DataFrame, labels: pd.DataFrame,
                vintage: date, cfg: dict) -> pd.DataFrame:
    """Rows for every series in [levels.wpsr], on the weeks where the series has a value."""
    L = cfg["levels"]
    av = availability.set_index("date")
    missing_av = [d for d in wide.index if d not in av.index]
    if missing_av:
        raise DataError(f"WPSR weeks without an availability row: {missing_av[:5]}")
    lab = {(r.series_id, r.date): r.known_issue for r in labels.itertuples()}
    brk = cfg["wpsr"]["known_issues"]["break_2015"]
    out = []
    for sid in L["wpsr"]:
        if sid not in wide.columns:
            raise DataError(f"WPSR series {sid} is in [levels.wpsr] but not in the weekly table")
        s = wide[sid].dropna()
        if sid in brk["series"]:            # new series from the break (A132): nothing before it
            s = s[[d >= brk["date"] for d in s.index]]
        for d, v in s.items():
            a = av.loc[d]
            ki = [x for x in (lab.get((sid, d), ""),) if x]
            if a["available_from"] is None or pd.isna(a["available_from"]):
                ki.append(L["pre_index_label"])
            restated = any(k.startswith(tuple(L["wpsr_restated"])) for k in lab.get((sid, d), "").split(" | ") if k)
            out.append((sid, _iso(d), _iso(a["available_from"]), str(int(v)), L["unit"],
                        f"series history released {vintage.isoformat()}",
                        L["restated_basis"] if restated else L["wpsr_basis"], " | ".join(ki)))
    return pd.DataFrame(out, columns=LEVEL_COLUMNS)


# ---------------------------------------------------------------- JODI

def month_end(m: str) -> str:
    y, mo = int(m[:4]), int(m[5:])
    return date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()


def jodi_sets(cfg: dict) -> dict:
    regions = {r["name"]: [m["code"] for m in r["members"]] for r in cfg["jodi"]["region"]}
    return {j["id"]: [c for c in regions[j["region"]] if c not in {e["code"] for e in j["excluded"]}]
            for j in cfg["levels"]["jodi"]}


def jodi_levels(stocks: pd.DataFrame, download: date, latest: str, cfg: dict) -> pd.DataFrame:
    """Each JODI region series: one row per month from first_month to latest."""
    check_config(cfg)
    L, j = cfg["levels"], cfg["jodi"]
    from crude_dashboard.indicators.inventory.jodi import month_range
    months = month_range(j["first_month"], latest)
    q3 = L["jodi_q3_label"].format(date=download.isoformat())
    out = []
    for spec in L["jodi"]:
        codes = jodi_sets(cfg)[spec["id"]]
        s = stocks[stocks["product"] == spec["product"]]
        absent = sorted(set(codes) - set(s["country"]))
        if absent:
            raise DataError(f"{spec['id']}: set member(s) with no rows in the JODI table: {absent}")
        v = s[s["country"].isin(codes)].pivot(index="month", columns="country", values="value").reindex(months)
        for m in months:
            row = v.loc[m, codes]
            lack = [c for c in codes if pd.isna(row[c])]
            ki = [q3]
            if m == latest:
                ki.append(L["jodi_provisional_label"])
            if lack:
                ki.append(L["jodi_blank_label"].format(codes=", ".join(lack)))
                value = ""
            else:
                value = f"{round(float(row.sum()), 4):.4f}"
            out.append((spec["id"], month_end(m), download.isoformat(), value, L["unit"],
                        f"downloaded {download.isoformat()}", L["jodi_basis"], " | ".join(ki)))
    return pd.DataFrame(out, columns=LEVEL_COLUMNS)


# ---------------------------------------------------------------- series list

def series_table(lev: pd.DataFrame, names: dict, cfg: dict) -> pd.DataFrame:
    L = cfg["levels"]
    out = []
    for sid, g in lev.groupby("series_id", sort=True):
        have = g[g["value"] != ""]
        first, last = have["data_date"].min(), have["data_date"].max()
        latest_av = have.loc[have["data_date"] == last, "available_from"].iloc[0]
        if sid in L["wpsr"]:
            m = L["wpsr"][sid]
            pre = int((g["available_from"] == "").sum())
            restated = []
            for lab in L["wpsr_restated"]:
                r = g[g["known_issue"].str.split(" | ", regex=False).map(lambda ks: any(k.startswith(lab) for k in ks))]
                if len(r):
                    restated.append(f"{lab}, {len(r)} week{'s' if len(r) != 1 else ''}, "
                                    f"{r['data_date'].min()} to {r['data_date'].max()}")
            brk = cfg["wpsr"]["known_issues"]["break_2015"]
            note = [f"weekly, {len(have)} weeks"]
            if pre:
                note.append(f"{pre} weeks before the issue index are prior history only (A132 D2)")
            if restated:
                note.append("restated weeks are latest revised, labelled")
            if sid in brk["series"]:
                note.append(f"new series from {brk['date'].isoformat()} (A132): the weeks before, on the old "
                            f"definition, are not in the table")
            basis = L["wpsr_basis"] + ("; latest revised: " + "; ".join(restated) if restated else "")
            out.append((sid, m["region"], "EIA WPSR", m["product"], m["stock_type"], names[sid], L["unit"],
                        "weekly", "; ".join(note), first, last, latest_av, cfg["wpsr"]["stale_days"], basis))
        else:
            spec = next(x for x in L["jodi"] if x["id"] == sid)
            codes = jodi_sets(cfg)[sid]
            reg = next(r for r in cfg["jodi"]["region"] if r["name"] == spec["region"])
            excl = "; ".join(f"{e['code']} excluded ({e['reason']})" for e in spec["excluded"])
            absent = reg.get("absent", [])
            n_all = len(reg["members"]) + len(absent)
            head = (f"{len(codes)} of {n_all} members, excludes "
                    + ", ".join(f"{a['iea']} ({a['code']} not in JODI)" for a in absent)
                    if absent else f"{len(codes)} of {n_all} members in the set")
            blank = int((g["value"] == "").sum())
            note = (f"{head}: {', '.join(codes)}" + (f"; {excl}" if excl else "")
                    + f"; {blank} of {len(g)} months blank (a set member missing)")
            definition = (f"JODI closing stocks (CLOSTLV), {JODI_PRODUCTS[spec['product']]}, thousand barrels "
                          f"(KBBL), summed over the set; includes government stocks; barrels "
                          f"{cfg['jodi']['notes']['tonnes_label']}")
            out.append((sid, spec["region"], "JODI Oil World Database", JODI_PRODUCTS[spec["product"]],
                        "combined", definition, L["unit"], "monthly", note, first, last, latest_av,
                        cfg["jodi"]["stale_days"], L["jodi_basis"]))
    return pd.DataFrame(out, columns=SERIES_COLUMNS)
