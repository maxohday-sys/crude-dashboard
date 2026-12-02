"""JODI Oil World Database reader and coverage checks (inventory I1.3).

Reads the yearly primary and secondary CSVs Max placed in data/raw/jodi/ (A143), checking them
before anything is used and raising DataError on anything it does not recognise (never
guessing, never filling):
- the folder holds exactly the files and documents listed in config.toml, each with its pinned
  SHA-256 and one shared download date (= available_from of every value, A128 item 7);
- every file: the header, two-letter areas, yyyy-mm months inside the file's own year, every
  product, flow, unit and assessment code in the JODI code list (jodi_short_names.pdf, copied
  into config), no key twice; full years hold 12 months, the latest year runs from January
  without a hole, and the first month is config's;
- closing stocks (CLOSTLV) in thousand barrels (KBBL) for crude oil (primary) and total oil
  products (secondary), values kept as published text with a float beside them; "-" is no
  value, kept and labelled (Max, A144); any other non-number stops; assessment codes kept;
- the country notes workbook: each OECD member's name and code (the IEA lists, Q8), and its
  reporting-unit note; a member's barrels are labelled as converted from metric tons only
  where its notes say so, and a member they do not cover stops;
- Max's rule (A144): KBBL "-" while KTONS or KL has a number is counted and listed; in a
  member country it stops until Max has seen the row (config kbbl_gap_seen). Claude's choices
  (A144): a negative stock or a missing row stops in a member and is listed elsewhere;
- coverage per region and product: months reported, gaps, and whether each member reports
  every month in each window; the latest month's coverage share for each window's gap-free
  set (the one regional sum I1 allows, used only here). The latest month is provisional.
Writes nothing. Archive copies (data/raw/jodi_archive/) are never read. Run:
    PYTHONPATH=src python -m crude_dashboard.indicators.inventory.jodi
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import openpyxl
import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import loader

KEY = ["REF_AREA", "TIME_PERIOD", "ENERGY_PRODUCT", "FLOW_BREAKDOWN", "UNIT_MEASURE"]
NO_ROW = "no row"


@dataclass
class JodiResult:
    download_date: date
    files: list            # (name, kind, year, rows, first month, last month)
    latest_month: str
    stocks: pd.DataFrame   # one row per country, month and read product
    kbbl_gaps: pd.DataFrame
    negatives: pd.DataFrame
    missing_rows: dict     # (product, country) -> [months with no closing-stock row]
    coverage: list
    shares: list
    absent: dict           # region -> ["Name (code)"]
    member_notes: dict     # code -> [(note type, text)]
    unit_notes: dict       # distinct reporting-unit note text -> [member codes]
    manual_points: list
    cfg: dict


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def month_range(a: str, b: str) -> list[str]:
    y, m = int(a[:4]), int(a[5:])
    out = []
    while f"{y}-{m:02d}" <= b:
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ---------------------------------------------------------------- the folder

def check_folder(raw: Path, j: dict) -> date:
    listed = {f["name"]: f for f in j["file"] + j["document"]}
    present = {p.name for p in raw.iterdir() if not p.name.startswith(".")}
    stray = sorted(present - set(listed))
    if stray:
        raise DataError(f"files in {raw} not listed in config.toml [jodi]: {', '.join(stray)}")
    missing = sorted(set(listed) - present)
    if missing:
        raise DataError(f"JODI files missing from {raw}: {', '.join(missing)}")
    for name, f in listed.items():
        if _sha(raw / name) != f["sha256"]:
            raise DataError(f"{name}: SHA-256 differs from config.toml (a new download must be re-pinned)")
    dates = sorted({f["downloaded"] for f in listed.values()})
    if len(dates) != 1:
        raise DataError(f"more than one download date in config.toml [jodi]: {', '.join(dates)} (A143)")
    years = {k: sorted(f["year"] for f in j["file"] if f["kind"] == k) for k in ("primary", "secondary")}
    for k, ys in years.items():
        if not ys or ys != list(range(ys[0], ys[0] + len(ys))) or ys != years["primary"]:
            raise DataError(f"JODI {k} files: years {ys} are not consecutive or differ between tables")
        if ys[0] != int(j["first_month"][:4]):
            raise DataError(f"JODI {k} files start in {ys[0]}, config first month is {j['first_month']}")
    return date.fromisoformat(dates[0])


# ---------------------------------------------------------------- one yearly file

def read_file(path: Path, kind: str, year: int, j: dict, last_year: bool) -> tuple[pd.DataFrame, list, set]:
    """Check one yearly CSV; return its closing-stock rows (read product; KBBL, KTONS, KL), months and areas.

    Keys cannot repeat across files: products differ by table and each file holds only its own
    year (checked here), so the within-file duplicate check covers the whole set (A143)."""
    with open(path, encoding=j["encoding"], newline="") as f:
        head = f.readline().rstrip("\r\n").split(",")
    if head != j["header"]:
        raise DataError(f"{path.name}: header {head} differs from config {j['header']}")
    try:
        df = pd.read_csv(path, dtype="category", keep_default_na=False, na_filter=False,
                         encoding=j["encoding"])
    except pd.errors.ParserError as e:
        raise DataError(f"{path.name}: a row has the wrong number of fields ({e})") from None
    codes = j["codes"]
    checks = [("REF_AREA", None, j["area_pattern"]), ("TIME_PERIOD", None, j["month_pattern"]),
              ("ENERGY_PRODUCT", codes["products"][kind], None), ("FLOW_BREAKDOWN", codes["flows"][kind], None),
              ("UNIT_MEASURE", codes["units"], None), ("ASSESSMENT_CODE", codes["assessment"], None)]
    for col, allowed, pattern in checks:
        vals = [str(v) for v in df[col].cat.categories]
        bad = [v for v in vals if (pattern and not re.match(pattern, v)) or (allowed is not None and v not in allowed)]
        if bad:
            raise DataError(f"{path.name}: {col} value(s) not in the JODI code list or format: {bad[:5]}")
    months = sorted(str(m) for m in df["TIME_PERIOD"].cat.categories if (df["TIME_PERIOD"] == m).any())
    outside = [m for m in months if int(m[:4]) != year]
    if outside:
        raise DataError(f"{path.name}: months outside its year {year}: {outside[:5]}")
    want = month_range(f"{year}-01", months[-1] if last_year else f"{year}-12")
    if months != want:
        raise DataError(f"{path.name}: months {months[0]}..{months[-1]} ({len(months)}) are not "
                        f"{'January to the latest month without a hole' if last_year else 'the 12 months of the year'}")
    dup = df.duplicated(KEY)
    if dup.any():
        r = df[dup].iloc[0]
        raise DataError(f"{path.name}: key {', '.join(str(r[c]) for c in KEY)} appears twice")
    prod = j["read"][kind]
    units = [j["unit"]] + j["other_units"]
    sel = df[(df["ENERGY_PRODUCT"] == prod) & (df["FLOW_BREAKDOWN"] == j["flow"]) & df["UNIT_MEASURE"].isin(units)]
    sel = sel.astype(str)
    num = re.compile(j["number_pattern"])
    kb = sel[sel["UNIT_MEASURE"] == j["unit"]]
    bad = kb[~kb["OBS_VALUE"].map(lambda v: bool(num.match(v)) or v == j["no_value_symbol"])]
    if len(bad):
        r = bad.iloc[0]
        raise DataError(f"{path.name}: OBS_VALUE {r['OBS_VALUE']!r} in a read row ({r['REF_AREA']} "
                        f"{r['TIME_PERIOD']} {prod} {j['flow']} {j['unit']}) is neither a number nor "
                        f"{j['no_value_symbol']!r} (A144)")
    return sel, months, {str(a) for a in df["REF_AREA"].cat.categories if (df["REF_AREA"] == a).any()}


# ---------------------------------------------------------------- country notes

@dataclass
class Notes:
    names: list        # (short name, name, code)
    unit_notes: dict   # code -> [text]
    listed: dict       # code -> [(type, text)]


def read_notes(path: Path, j: dict) -> Notes:
    n = j["notes"]
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    for s in n["note_sheets"] + [n["names_sheet"]]:
        if s not in wb.sheetnames:
            raise DataError(f"{path.name}: no sheet {s!r} (sheets: {wb.sheetnames})")
    rows = list(wb[n["names_sheet"]].iter_rows(values_only=True))
    if list(rows[0][:3]) != n["names_header"]:
        raise DataError(f"{path.name} {n['names_sheet']}: header {rows[0][:3]} differs from config")
    names = [tuple("" if v is None else str(v).strip() for v in r[:3]) for r in rows[1:] if any(r[:3])]
    unit_notes, listed = {}, {}
    for s in n["note_sheets"]:
        rows = list(wb[s].iter_rows(values_only=True))
        if list(rows[0][:3]) != n["note_header"]:
            raise DataError(f"{path.name} {s}: header {rows[0][:3]} differs from config")
        for r in rows[1:]:
            if not r or r[0] is None:
                continue
            code, typ, text = str(r[0]).strip(), r[1], "" if r[2] is None else str(r[2])
            typ = " ".join(str(typ or "").split())
            if typ == n["unit_note_type"]:
                unit_notes.setdefault(code, []).append(text)
            elif typ in {" ".join(t.split()) for t in n["listed_note_types"]} and text.strip():
                listed.setdefault(code, []).append((typ, " ".join(text.split())))
    wb.close()
    return Notes(names, unit_notes, listed)


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def check_members(j: dict, notes: Notes, areas: set) -> tuple[dict, dict]:
    """Regions -> member codes, checked against the notes and the CSVs; returns (basis, absent)."""
    n = j["notes"]
    basis, absent = {}, {}
    note_names = {(name, code) for _, name, code in notes.names}
    for reg in j["region"]:
        for m in reg["members"]:
            if (m["notes"], m["code"]) not in note_names:
                raise DataError(f"{reg['name']} member {m['iea']}: no row named {m['notes']!r} with code "
                                f"{m['code']} in the country notes' Country names sheet")
            if m["code"] not in areas:
                raise DataError(f"{reg['name']} member {m['iea']} ({m['code']}): no rows in the JODI files")
            texts = notes.unit_notes.get(m["code"], [])
            if not texts or not all(any(p in _norm(t) for p in n["tonnes_phrases"]) for t in texts):
                raise DataError(f"{reg['name']} member {m['iea']} ({m['code']}): the country notes' reporting "
                                f"unit notes do not all say metric tons converted to volume: {texts}")
            basis[m["code"]] = n["tonnes_label"]
        for a in reg.get("absent", []):
            if a["code"] in areas or a["code"] in {c for _, _, c in notes.names} or \
                    a["iea"] in {name for _, name, _ in notes.names}:
                raise DataError(f"{reg['name']}: {a['iea']} ({a['code']}) is listed as absent but appears "
                                f"in the JODI files or the country notes")
            absent.setdefault(reg["name"], []).append(f"{a['iea']} ({a['code']})")
    return basis, absent


# ---------------------------------------------------------------- tables and coverage

def build_stocks(sel: pd.DataFrame, j: dict, basis: dict, latest: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """One row per country, month and read product (KBBL), with the other units beside it."""
    wide = sel.pivot_table(index=["REF_AREA", "TIME_PERIOD", "ENERGY_PRODUCT"], columns="UNIT_MEASURE",
                           values=["OBS_VALUE", "ASSESSMENT_CODE"], aggfunc="first")
    out = pd.DataFrame({
        "country": wide.index.get_level_values(0), "month": wide.index.get_level_values(1),
        "product": wide.index.get_level_values(2),
        "value_text": wide[("OBS_VALUE", j["unit"])].values,
        "assessment_code": wide[("ASSESSMENT_CODE", j["unit"])].values,
        "ktons_text": wide[("OBS_VALUE", "KTONS")].values if ("OBS_VALUE", "KTONS") in wide else None,
        "kl_text": wide[("OBS_VALUE", "KL")].values if ("OBS_VALUE", "KL") in wide else None,
    })
    out = out[out["value_text"].notna()].copy()
    months = month_range(j["first_month"], latest)
    missing = {}
    full = []
    for p in sorted(out["product"].unique()):
        areas = sorted(out.loc[out["product"] == p, "country"].unique())
        idx = pd.MultiIndex.from_product([areas, months], names=["country", "month"])
        have = out[out["product"] == p].set_index(["country", "month"])
        lack = idx.difference(have.index)
        for c, m in lack:
            missing.setdefault((p, c), []).append(m)
        add = pd.DataFrame({"country": [c for c, _ in lack], "month": [m for _, m in lack], "product": p,
                            "value_text": NO_ROW, "assessment_code": "", "ktons_text": "", "kl_text": ""})
        full.append(pd.concat([out[out["product"] == p], add], ignore_index=True))
    out = pd.concat(full, ignore_index=True).sort_values(["product", "country", "month"], ignore_index=True)
    num = re.compile(j["number_pattern"])
    isnum = out["value_text"].map(lambda v: bool(num.match(v)))
    out["value"] = pd.to_numeric(out["value_text"].where(isnum), errors="coerce").astype(float)
    out["symbol"] = out["value_text"].where(~isnum, "")
    out["symbol_label"] = out["symbol"].map({j["no_value_symbol"]: j["no_value_label"],
                                             NO_ROW: "no closing-stock row in the file"}).fillna("")
    out["assessment_label"] = out["assessment_code"].map(j["codes"]["assessment"]).fillna("")
    out["flow"], out["unit"] = j["flow"], j["unit"]
    out["basis"] = out["country"].map(basis).fillna(j["notes"]["other_basis_label"])
    out["provisional"] = out["month"] == latest
    other = out[["ktons_text", "kl_text"]].fillna("").map(lambda v: bool(num.match(v))).any(axis=1)
    gaps = out[(out["symbol"] == j["no_value_symbol"]) & other][
        ["country", "month", "product", "ktons_text", "kl_text"]].reset_index(drop=True)
    return out, gaps, missing


def windows(j: dict, latest: str) -> dict:
    w = {f"since {s}": month_range(s, latest) for s in j["coverage_since"]}
    allm = month_range(j["first_month"], latest)
    w[f"last {j['coverage_last_months']} months"] = allm[-j["coverage_last_months"]:]
    return w


def _runs(months: list[str]) -> list[tuple[str, str]]:
    out = []
    for m in months:
        if out and month_range(out[-1][1], m)[1:] == [m]:
            out[-1] = (out[-1][0], m)
        else:
            out.append((m, m))
    return out


def coverage(stocks: pd.DataFrame, j: dict, latest: str) -> tuple[list, list]:
    W = windows(j, latest)
    cov, shares = [], []
    for reg in j["region"]:
        codes = [m["code"] for m in reg["members"]]
        for p in sorted(stocks["product"].unique()):
            s = stocks[stocks["product"] == p].set_index(["country", "month"])["value"]
            rows = {}
            for c in codes:
                v = s.xs(c, level=0)
                blank = sorted(v[v.isna()].index)
                rows[c] = {"region": reg["name"], "product": p, "code": c,
                           "months_reported": int(v.notna().sum()), "gaps": _runs(blank),
                           "complete": {w: bool(v.reindex(ms).notna().all()) for w, ms in W.items()}}
                cov.append(rows[c])
            rep = [c for c in codes if pd.notna(s.get((c, latest)))]
            for w in W:
                free = [c for c in codes if rows[c]["complete"][w]]
                fs, rs = sum(s[(c, latest)] for c in free), sum(s[(c, latest)] for c in rep)
                shares.append({"region": reg["name"], "product": p, "window": w, "gap_free": sorted(free),
                               "reporting": sorted(rep), "gap_free_sum": fs, "reporting_sum": rs,
                               "share": fs / rs if rs else float("nan")})
    return cov, shares


# ---------------------------------------------------------------- run and report

def run(cfg: dict | None = None, raw: Path | None = None) -> JodiResult:
    cfg = cfg or loader.load_config()
    j = cfg["jodi"]
    raw = raw or paths.raw_dir(j["source_dir"])
    dl = check_folder(raw, j)
    files, parts, areas = [], [], set()
    last = max(f["year"] for f in j["file"])
    for f in sorted(j["file"], key=lambda f: (f["kind"], f["year"])):
        sel, months, a = read_file(raw / f["name"], f["kind"], f["year"], j, f["year"] == last)
        files.append((f["name"], f["kind"], f["year"], len(sel), months[0], months[-1]))
        parts.append(sel)
        areas |= a
    sel = pd.concat(parts, ignore_index=True)
    latest = max(x[5] for x in files)
    if latest >= dl.isoformat()[:7]:
        raise DataError(f"latest JODI month {latest} is not before the download month {dl.isoformat()[:7]}")
    notes = read_notes(raw / j["notes"]["file"], j)
    basis, absent = check_members(j, notes, areas)
    for p in j["read"].values():
        have = set(sel.loc[sel["ENERGY_PRODUCT"] == p, "REF_AREA"])
        lack = sorted(m["code"] for r in j["region"] for m in r["members"] if m["code"] not in have)
        if lack:
            raise DataError(f"OECD member(s) with no closing-stock rows for {p}: {', '.join(lack)}")
    stocks, gaps, missing = build_stocks(sel, j, basis, latest)
    member = {m["code"] for r in j["region"] for m in r["members"]}
    seen = {(s["code"], s["month"], s["product"]) for s in j.get("kbbl_gap_seen", [])}
    gaps["member"] = gaps["country"].isin(member)
    gaps["seen"] = [(c, m, p) in seen for c, m, p in zip(gaps["country"], gaps["month"], gaps["product"])]
    unseen = gaps[gaps["member"] & ~gaps["seen"]]
    if len(unseen):
        raise DataError("KBBL is '-' while KTONS or KL has a number, in an OECD member country; Max sees "
                        "these rows before the build goes on (A144): " + "; ".join(
                            f"{r.country} {r.month} {r.product} KTONS {r.ktons_text or '-'} KL {r.kl_text or '-'}"
                            for r in unseen.itertuples()))
    used = set(zip(gaps["country"], gaps["month"], gaps["product"]))
    stale = sorted(seen - used)
    if stale:
        raise DataError(f"config kbbl_gap_seen lists rows that are not KBBL gaps in the files: {stale}")
    neg = stocks[stocks["value"] < 0][["country", "month", "product", "value_text"]].reset_index(drop=True)
    if neg["country"].isin(member).any():
        r = neg[neg["country"].isin(member)].iloc[0]
        raise DataError(f"negative closing stock in an OECD member: {r.country} {r.month} {r['product']} "
                        f"{r.value_text} (A144)")
    bad = sorted(k for k in missing if k[1] in member)
    if bad:
        raise DataError(f"no closing-stock row in the files for OECD member(s): "
                        + "; ".join(f"{c} {p} {', '.join(missing[(p, c)])}" for p, c in bad))
    cov, shares = coverage(stocks, j, latest)
    member_notes = {c: notes.listed.get(c, []) for c in sorted(member)}
    unit_texts = {}
    for c in sorted(member):
        for t in notes.unit_notes.get(c, []):
            unit_texts.setdefault(" ".join(t.split()), []).append(c)
    return JodiResult(dl, files, latest, stocks, gaps, neg, missing, cov, shares, absent, member_notes,
                      unit_texts, j["manual_point"], cfg)


def _rng(gs: list) -> str:
    return ", ".join(a if a == b else f"{a} to {b}" for a, b in gs) or "none"


def format_report(r: JodiResult) -> str:
    j = r.cfg["jodi"]
    s = r.stocks
    L = [f"JODI Oil World Database validation (inventory I1.3), closing stocks in {j['codes']['units'][j['unit']]}",
         f"Downloaded {r.download_date} (available_from of every value); data {j['first_month']} to "
         f"latest month {r.latest_month} (provisional); values computed on JODI's latest revised data "
         f"as of {r.download_date}, not point-in-time (Q3).", "", "Files:"]
    L += [f"  {n}: {k} {y}, {rows} read rows, {a} to {b}" for n, k, y, rows, a, b in r.files]
    L += ["", "Read rows per product:"]
    for p in sorted(s["product"].unique()):
        x = s[s["product"] == p]
        L.append(f"  {p} ({j['read']['primary'] == p and 'primary' or 'secondary'}): {len(x)} country-months, "
                 f"{int(x['value'].notna().sum())} numbers, {int((x['symbol'] == j['no_value_symbol']).sum())} "
                 f"'{j['no_value_symbol']}' ({j['no_value_label']}), {int((x['symbol'] == NO_ROW).sum())} no row")
        ac = x[x["assessment_code"] != ""]["assessment_code"].value_counts().sort_index()
        L.append("    assessment codes: " + ", ".join(f"{k} {j['codes']['assessment'][k]}: {v}" for k, v in ac.items()))
    L += ["", f"KBBL '{j['no_value_symbol']}' while KTONS or KL has a number (Max, A144): {len(r.kbbl_gaps)} rows"]
    for p in sorted(r.kbbl_gaps["product"].unique()):
        g = r.kbbl_gaps[r.kbbl_gaps["product"] == p]
        L.append(f"  {p}: {len(g)} rows, countries {', '.join(sorted(g['country'].unique()))}")
    for x in r.kbbl_gaps[r.kbbl_gaps["member"]].itertuples():
        L.append(f"  OECD member: {x.country} {x.month} {x.product} KTONS {x.ktons_text or '-'} KL "
                 f"{x.kl_text or '-'} (seen by Max: {'yes' if x.seen else 'no'})")
    L += ["", f"Negative closing stocks (listed; none in an OECD member): {len(r.negatives)}"]
    L += [f"  {x.country} {x.month} {x.product} {x.value_text}" for x in r.negatives.itertuples()]
    L += ["", f"Missing closing-stock rows (counted as gaps; none in an OECD member): "
              f"{sum(len(v) for v in r.missing_rows.values())}"]
    L += [f"  {p} {c}: {', '.join(v)}" for (p, c), v in sorted(r.missing_rows.items())]
    L += ["", f"Regions ({j['regions_source']['citation']}); barrels of every member are "
              f"{j['notes']['tonnes_label']}:"]
    for reg in j["region"]:
        L.append(f"  {reg['name']}: {len(reg['members'])} members in JODI; absent: "
                 f"{', '.join(r.absent.get(reg['name'], [])) or 'none'}")
        for p in sorted(s["product"].unique()):
            rows = [c for c in r.coverage if c["region"] == reg["name"] and c["product"] == p]
            L.append(f"    {p}:")
            for w in windows(j, r.latest_month):
                ok = [c["code"] for c in rows if c["complete"][w]]
                L.append(f"      every month {w}: {len(ok)} of {len(rows)}: {', '.join(ok)}")
            for c in rows:
                if c["gaps"]:
                    L.append(f"      {c['code']}: {c['months_reported']} months reported; gaps {_rng(c['gaps'])}")
            for sh in [x for x in r.shares if x["region"] == reg["name"] and x["product"] == p]:
                L.append(f"      coverage share {r.latest_month}, gap-free {sh['window']}: "
                         f"{sh['gap_free_sum']:.4f} / {sh['reporting_sum']:.4f} = {sh['share']:.6f} "
                         f"(gap-free: {', '.join(sh['gap_free']) or 'none'}; reporting: {', '.join(sh['reporting'])})")
    L += ["", "Definition and methodology points in the manual (PDF pages):"]
    L += [f"  p.{m['page']}: {m['text']}" for m in r.manual_points]
    L += ["", "Reporting-unit notes of the OECD members (distinct texts, with the members each covers):"]
    L += [f"  [{', '.join(cs)}]: {t}" for t, cs in r.unit_notes.items()]
    L += ["", "Country notes of the OECD members (country specific notes, outstanding data issues):"]
    for c, ns in r.member_notes.items():
        for typ, text in ns:
            L.append(f"  {c} [{typ}]: {text}")
    return "\n".join(L)


def main() -> None:
    print(format_report(run()))


if __name__ == "__main__":
    main()
