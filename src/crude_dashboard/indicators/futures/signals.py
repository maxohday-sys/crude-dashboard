"""Phase 3 signals from the Phase 2 series.

P3.1 curve shape (group 1; A75, A76, decided by Max): on each ICE trading day, the
rank-based spreads near minus far, in $/bbl (A74), and the same spread as a percentage
of that day's M1 price, 100 x (P_near - P_far) / P_M1. Rank-based means the legs follow
the rank series (A69): on an expiry the legs change contract, by design.
A rank missing on a day, a blank leg price or a non-positive M1 price stops the build;
nothing is filled. A spread for day t uses only day t's settlements, so there is no
look-ahead.

P3.2 extremity (group 2; A76, decided by Max): percentile and z-score of each spread as
a percentage of M1 against its own prior values only, with the shared conventions
(docs/architecture.md, core.prior_stats): mid-rank, the current day excluded, ties
compared at 10 decimals, z-score with ddof = 1; expanding window with at least 756 prior
values and rolling window of exactly the last 1,260 (blank below the minimum).

P3.3 spread momentum (group 3; A75, A79, A84, decided by Max): for each rolled spread
(main roll rule N = 5 only; legs held as a fixed pair between rolls, A74), the change
over h ICE trading days, chained(t) - chained(t - h), in $/bbl, and scaled by M1:
100 x change / the rank-based M1 settlement on day t - h. The change uses each leg's
own prices, so it never jumps at a roll. Blank for the first h days. Percentiles and
z-scores of the scaled change use the shared conventions (as extremity). Uses data to
day t only.

P3.4 curvature (group 4; A77, decided by Max): rank-based butterflies of three adjacent
ranks, P_a - 2 x P_b + P_c in $/bbl, and as % of M1 (A77, A88). Percentiles and
z-scores on the % of M1 value with the shared conventions. One flag per window:
"unusual: low" when that window's percentile is at or below 0.10, "unusual: high" at or
above 0.90 (both bounds inclusive). The dashboard flag is the rolling one (A88, config
dashboard_flag_window). Descriptive labels, not signals (A9).

P3.5 price momentum (group 6; A79, decided by Max): log returns in percent of the rolled
series (main roll rule N = 5, decided by Max, A88) over h ICE trading days,
chained_log_pct(t) - chained_log_pct(t - h), for the configured ranks; front vs back
repricing = the near rank's return minus the far rank's over the same window (M1 minus
M12). Each return is inside the held contracts, never spliced. Percentiles and z-scores
on the log return with the shared conventions (decided by Max, A88). Uses data to day t only.

P3.7 relative value (group 5; A78, accepted by Max, A91): for each pair of adjacent
equal-width spreads sharing one leg (y = M1-M2 on x = M2-M3, M3-M6 on M6-M9, M6-M9 on
M9-M12), both as % of M1 from the rank series: on day t, ordinary least squares
y = a + b x with an intercept on all days before t (at least 756), residual
e_t = y_t - (a + b x_t), z = e_t / the fit's residual standard deviation
(sqrt(sum of squared in-sample residuals / (n - 2))). Flag "residual high" when z > 2,
"residual low" when z < -2 (strict, a descriptive label, A9); z is blank when that
standard deviation is 0 at 10 decimals (the shared tie rounding, A25). Each row carries a, b and, for Phase 5's liquidity filters,
each leg's volume, open interest (with its later availability, A57) and
unchanged-settlement flag. The dashboard flag is the flag, except for the pairs in config
rv_dashboard_exclude, which stay in the output as diagnostics only (A93: the front pair is
mostly a roll-cycle effect and 0.90 correlated with the front butterfly). Uses data to
day t only.
Built by the futures build: PYTHONPATH=src python -m crude_dashboard.indicators.futures.build
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.core.stats import prior_stats

SHAPE_COLUMNS = ["date", "pair", "near_rank", "far_rank", "ticker_near", "ticker_far", "spread_usd_bbl",
                 "px_m1", "spread_pct_m1", "price_available_from", "known_issue"]


def _label(*labels):
    found = [x for x in labels if isinstance(x, str) and x]
    return " | ".join(dict.fromkeys(found)) if found else None


def curve_shape(ranks: pd.DataFrame, pairs) -> pd.DataFrame:
    """One row per day and (near_rank, far_rank) pair."""
    pairs = [tuple(p) for p in pairs]
    have = set(ranks["rank"].unique())
    for near, far in pairs:
        if not near < far:
            raise DataError(f"spread M{near}-M{far}: the near rank must be below the far rank")
        for k in (near, far, 1):
            if k not in have:
                raise DataError(f"spread M{near}-M{far}: M{k} is not in the rank series")
    recs = []
    g = ranks.sort_values(["date", "rank"], kind="stable")
    for d, day in g.groupby("date", sort=True):
        by = {k: (t, p, a, ki) for k, t, p, a, ki in zip(day["rank"], day["ticker"], day["px_last"],
                                                         day["price_available_from"], day["known_issue"])}
        for k in sorted({1, *(x for pr in pairs for x in pr)}):
            if k not in by:
                raise DataError(f"data missing: M{k} is not in the rank series on {d}")
            if pd.isna(by[k][1]):
                raise DataError(f"data missing: M{k} has no price on {d}")
        m1 = by[1][1]
        if m1 <= 0:
            raise DataError(f"curve shape on {d}: M1 price {m1} is not a positive price")
        for near, far in pairs:
            a, b = by[near], by[far]
            s = a[1] - b[1]
            recs.append((d, f"M{near}-M{far}", near, far, a[0], b[0], s, m1, 100 * s / m1, by[1][2],
                         _label(a[3], b[3])))
    df = pd.DataFrame(recs, columns=SHAPE_COLUMNS)
    for c in ("near_rank", "far_rank"):
        df[c] = df[c].astype("int64")
    for c in ("spread_usd_bbl", "px_m1", "spread_pct_m1"):
        df[c] = df[c].astype("float64")
    df["known_issue"] = df["known_issue"].astype(object)
    return df


EXTREMITY_COLUMNS = ["date", "pair", "window", "value", "n_prior", "percentile", "zscore", "price_available_from"]
WINDOWS = ("expanding", "rolling")


def extremity(shape: pd.DataFrame, min_prior: int, window: int, decimals: int) -> pd.DataFrame:
    """Long table, date-major: one row per (date, pair, window) on spread_pct_m1."""
    if shape["spread_pct_m1"].isna().any():
        raise DataError("data missing: blank spread in the curve-shape table")
    pairs = list(dict.fromkeys(shape["pair"]))
    blocks = []
    for p_order, pair in enumerate(pairs):
        g = shape[shape["pair"] == pair].sort_values("date", kind="stable").reset_index(drop=True)
        if g["date"].duplicated().any():
            raise DataError(f"curve shape {pair}: duplicate dates")
        for w_order, (wname, kw) in enumerate(zip(WINDOWS, ({"min_prior": min_prior}, {"window": window}))):
            st = prior_stats(g["spread_pct_m1"], decimals=decimals, **kw)
            blocks.append(pd.DataFrame({
                "date": g["date"], "pair": pair, "window": wname, "value": g["spread_pct_m1"].astype("float64"),
                "n_prior": st["n_prior"], "percentile": st["percentile"], "zscore": st["zscore"],
                "price_available_from": g["price_available_from"],
                "_row": range(len(g)), "_series": p_order * 2 + w_order}))
    if not blocks:
        return pd.DataFrame(columns=EXTREMITY_COLUMNS)
    out = pd.concat(blocks, ignore_index=True).sort_values(["_row", "_series"], kind="stable")
    return out.drop(columns=["_row", "_series"]).reset_index(drop=True)


STAT_SUFFIXES = ("expanding", "rolling")
MOMENTUM_COLUMNS = ["date", "pair", "horizon_days", "base_date", "chg_usd_bbl", "px_m1_base", "chg_pct_m1",
                    "n_prior_expanding", "percentile_expanding", "zscore_expanding",
                    "n_prior_rolling", "percentile_rolling", "zscore_rolling", "price_available_from"]


def _add_stats(df: pd.DataFrame, value: str, min_prior: int, window: int, decimals: int) -> pd.DataFrame:
    """df is one series in date order; adds n_prior/percentile/zscore for both windows."""
    df = df.reset_index(drop=True)
    for suffix, kw in zip(STAT_SUFFIXES, ({"min_prior": min_prior}, {"window": window})):
        st = prior_stats(df[value], decimals=decimals, **kw)
        df[f"n_prior_{suffix}"], df[f"percentile_{suffix}"], df[f"zscore_{suffix}"] = (
            st["n_prior"], st["percentile"], st["zscore"])
    return df


def _m1_prices(ranks: pd.DataFrame) -> dict:
    m1 = ranks[ranks["rank"] == 1]
    return dict(zip(m1["date"], m1["px_last"]))


def spread_momentum(spreads: pd.DataFrame, ranks: pd.DataFrame, horizons, n_roll: int, min_prior: int,
                    window: int, decimals: int) -> pd.DataFrame:
    """One row per (date, pair, horizon), date-major."""
    if spreads.empty:  # no spread pairs configured
        return pd.DataFrame(columns=MOMENTUM_COLUMNS)
    sp = spreads[spreads["n_roll"] == n_roll]
    if sp.empty:
        raise DataError(f"spread momentum: no rolled spreads with N = {n_roll}")
    m1 = _m1_prices(ranks)
    rank_days = sorted(ranks["date"].unique())
    pairs = list(dict.fromkeys(zip(sp["near_rank"], sp["far_rank"])))
    blocks = []
    for p_order, (near, far) in enumerate(pairs):
        g = sp[(sp["near_rank"] == near) & (sp["far_rank"] == far)].sort_values("date", kind="stable")
        days, ch = g["date"].tolist(), g["chained_usd_bbl"].tolist()
        if days != rank_days:
            raise DataError(f"spread momentum M{near}-M{far}: its days differ from the rank series days")
        for h_order, h in enumerate(horizons):
            recs = []
            for i, d in enumerate(days):
                if i < h:
                    recs.append((d, None, None, None, None))
                    continue
                b = days[i - h]
                px = m1.get(b)
                if px is None or pd.isna(px) or px <= 0:
                    raise DataError(f"data missing: no M1 price on {b} (base of the {h}-day change on {d})")
                chg = ch[i] - ch[i - h]
                recs.append((d, b, chg, px, 100 * chg / px))
            t = pd.DataFrame(recs, columns=["date", "base_date", "chg_usd_bbl", "px_m1_base", "chg_pct_m1"])
            for c in ("chg_usd_bbl", "px_m1_base", "chg_pct_m1"):
                t[c] = t[c].astype("float64")
            t["base_date"] = t["base_date"].astype(object)
            t = _add_stats(t, "chg_pct_m1", min_prior, window, decimals)
            t["pair"], t["horizon_days"] = f"M{near}-M{far}", int(h)
            t["price_available_from"] = g["price_available_from"].tolist()
            t["_row"], t["_series"] = range(len(t)), p_order * len(horizons) + h_order
            blocks.append(t)
    out = pd.concat(blocks, ignore_index=True).sort_values(["_row", "_series"], kind="stable")
    out = out.drop(columns=["_row", "_series"])[MOMENTUM_COLUMNS].reset_index(drop=True)
    out["horizon_days"] = out["horizon_days"].astype("int64")
    return out


CURVATURE_COLUMNS = ["date", "butterfly", "ticker_a", "ticker_b", "ticker_c", "fly_usd_bbl", "px_m1", "fly_pct_m1",
                     "n_prior_expanding", "percentile_expanding", "zscore_expanding",
                     "n_prior_rolling", "percentile_rolling", "zscore_rolling", "flag_expanding", "flag_rolling",
                     "dashboard_flag", "price_available_from", "known_issue"]


def unusual_flag(percentile, low: float, high: float):
    """'unusual: low' at or below low, 'unusual: high' at or above high, else None."""
    if percentile is None or pd.isna(percentile):
        return None
    if percentile <= low:
        return "unusual: low"
    if percentile >= high:
        return "unusual: high"
    return None


def curvature(ranks: pd.DataFrame, butterflies, min_prior: int, window: int, decimals: int, low: float,
              high: float, dashboard: str) -> pd.DataFrame:
    """One row per (date, butterfly), date-major."""
    if dashboard not in STAT_SUFFIXES:
        raise DataError(f"dashboard flag window must be one of {STAT_SUFFIXES}, got {dashboard!r}")
    flies = [tuple(f) for f in butterflies]
    for a, b, c in flies:
        if not (b == a + 1 and c == b + 1):
            raise DataError(f"butterfly M{a}-2M{b}+M{c}: legs must be three adjacent ranks")
    have = set(ranks["rank"].unique())
    for f in flies:
        for k in (*f, 1):
            if k not in have:
                raise DataError(f"butterfly M{f[0]}-2M{f[1]}+M{f[2]}: M{k} is not in the rank series")
    need = sorted({1, *(k for f in flies for k in f)})
    recs = {f: [] for f in flies}
    g = ranks.sort_values(["date", "rank"], kind="stable")
    for d, day in g.groupby("date", sort=True):
        by = {k: (t, p, a, ki) for k, t, p, a, ki in zip(day["rank"], day["ticker"], day["px_last"],
                                                         day["price_available_from"], day["known_issue"])}
        for k in need:
            if k not in by:
                raise DataError(f"data missing: M{k} is not in the rank series on {d}")
            if pd.isna(by[k][1]):
                raise DataError(f"data missing: M{k} has no price on {d}")
        m1 = by[1][1]
        if m1 <= 0:
            raise DataError(f"curvature on {d}: M1 price {m1} is not a positive price")
        for f in flies:
            a, b, c = (by[k] for k in f)
            v = a[1] - 2 * b[1] + c[1]
            recs[f].append((d, a[0], b[0], c[0], v, m1, 100 * v / m1, by[1][2], _label(a[3], b[3], c[3])))
    blocks = []
    for order, f in enumerate(flies):
        t = pd.DataFrame(recs[f], columns=["date", "ticker_a", "ticker_b", "ticker_c", "fly_usd_bbl", "px_m1",
                                           "fly_pct_m1", "price_available_from", "known_issue"])
        for col in ("fly_usd_bbl", "px_m1", "fly_pct_m1"):
            t[col] = t[col].astype("float64")
        t = _add_stats(t, "fly_pct_m1", min_prior, window, decimals)
        t["butterfly"] = f"M{f[0]}-2M{f[1]}+M{f[2]}"
        for w in STAT_SUFFIXES:
            t[f"flag_{w}"] = [unusual_flag(p, low, high) for p in t[f"percentile_{w}"]]
        t["dashboard_flag"] = t[f"flag_{dashboard}"]
        t["_row"], t["_series"] = range(len(t)), order
        blocks.append(t)
    if not blocks:
        return pd.DataFrame(columns=CURVATURE_COLUMNS)
    out = pd.concat(blocks, ignore_index=True).sort_values(["_row", "_series"], kind="stable")
    out = out[CURVATURE_COLUMNS].reset_index(drop=True)
    for col in ("flag_expanding", "flag_rolling", "dashboard_flag", "known_issue"):
        out[col] = out[col].astype(object)
    return out


PRICE_MOMENTUM_COLUMNS = ["date", "series", "horizon_days", "base_date", "ret_log_pct",
                          "n_prior_expanding", "percentile_expanding", "zscore_expanding",
                          "n_prior_rolling", "percentile_rolling", "zscore_rolling", "price_available_from"]


def price_momentum(rolled: pd.DataFrame, ranks_used, front_back, horizons, n_roll: int, min_prior: int,
                   window: int, decimals: int) -> pd.DataFrame:
    """One row per (date, series, horizon), date-major; series M<k> and M<a>-M<b>."""
    ro = rolled[rolled["n_roll"] == n_roll]
    if ro.empty:
        raise DataError(f"price momentum: no rolled series with N = {n_roll}")
    fb = tuple(front_back)
    need = list(dict.fromkeys([*ranks_used, *fb]))
    chained, days, avail = {}, None, None
    for k in need:
        g = ro[ro["rank"] == k].sort_values("date", kind="stable")
        if g.empty:
            raise DataError(f"price momentum: M{k} is not in the rolled series (N = {n_roll})")
        d = g["date"].tolist()
        if days is None:
            days, avail = d, g["price_available_from"].tolist()
        elif d != days:
            raise DataError(f"price momentum: rolled M{k} days differ from the other ranks' days")
        chained[k] = g["chained_log_pct"].tolist()
    series = [(f"M{k}", lambda i, j, k=k: chained[k][i] - chained[k][j]) for k in ranks_used]
    if fb:
        a, b = fb
        series.append((f"M{a}-M{b}", lambda i, j: (chained[a][i] - chained[a][j]) - (chained[b][i] - chained[b][j])))
    blocks = []
    for s_order, (name, fn) in enumerate(series):
        for h_order, h in enumerate(horizons):
            recs = [(d, None, None) if i < h else (d, days[i - h], fn(i, i - h)) for i, d in enumerate(days)]
            t = pd.DataFrame(recs, columns=["date", "base_date", "ret_log_pct"])
            t["ret_log_pct"] = t["ret_log_pct"].astype("float64")
            t["base_date"] = t["base_date"].astype(object)
            t = _add_stats(t, "ret_log_pct", min_prior, window, decimals)
            t["series"], t["horizon_days"], t["price_available_from"] = name, int(h), avail
            t["_row"], t["_series"] = range(len(t)), s_order * len(horizons) + h_order
            blocks.append(t)
    out = pd.concat(blocks, ignore_index=True).sort_values(["_row", "_series"], kind="stable")
    out = out[PRICE_MOMENTUM_COLUMNS].reset_index(drop=True)
    out["horizon_days"] = out["horizon_days"].astype("int64")
    return out


def format_price_momentum_section(pm: pd.DataFrame) -> str:
    L = ["== Price momentum (A79) ==",
         "Rolled log returns in percent (N = 5) over h ICE trading days; front vs back = near minus far rank return.",
         f"{len(pm):,} rows."]
    if len(pm):
        last = pm[pm["date"] == pm["date"].max()]
        L.append(f"Latest day {last['date'].iloc[0]}:")
        L += [f"  {r.series:7s} {r.horizon_days:3d}d  {r.ret_log_pct:9.4f}  expanding "
              + ("blank" if pd.isna(r.percentile_expanding) else f"{r.percentile_expanding:.6f}")
              + " z " + ("blank" if pd.isna(r.zscore_expanding) else f"{r.zscore_expanding:.6f}")
              for r in last.itertuples()]
    return "\n".join(L)


RV_LEGS = ("near", "mid", "far")
RV_COLUMNS = (["date", "pair", "y_pct_m1", "x_pct_m1", "n_prior", "a", "b", "residual", "resid_sd", "zscore", "flag",
               "dashboard_flag"]
              + [f"ticker_{leg}" for leg in RV_LEGS] + [f"volume_{leg}" for leg in RV_LEGS]
              + [f"oi_{leg}" for leg in RV_LEGS] + [f"oi_available_from_{leg}" for leg in RV_LEGS]
              + [f"unchanged_{leg}" for leg in RV_LEGS] + ["price_available_from", "known_issue"])
DTE_BUCKETS = [(1, 7), (8, 14), (15, 21), (22, 28), (29, 34)]  # M1 calendar days to expiry (report only)


def rv_flag(z, flag_z: float):
    """'residual high' when z > flag_z, 'residual low' when z < -flag_z (strict), else None."""
    if z is None or pd.isna(z):
        return None
    if z > flag_z:
        return "residual high"
    if z < -flag_z:
        return "residual low"
    return None


def relative_value(ranks: pd.DataFrame, daily: pd.DataFrame, pairs, min_prior: int, flag_z: float,
                   dashboard_exclude=()) -> pd.DataFrame:
    """One row per (date, pair), date-major. pairs: (y_near, y_far, x_near, x_far) ranks."""
    pairs = [tuple(p) for p in pairs]
    labels = {f"M{yn}-M{yf} on M{xn}-M{xf}" for yn, yf, xn, xf in pairs}
    unknown = sorted(set(dashboard_exclude) - labels)
    if unknown:
        raise DataError(f"relative value: rv_dashboard_exclude names pairs that are not configured: {unknown}")
    for yn, yf, xn, xf in pairs:
        if not (yn < yf == xn < xf):
            raise DataError(f"relative value M{yn}-M{yf} on M{xn}-M{xf}: the two spreads must share one leg "
                            f"(y's far leg is x's near leg)")
        if yf - yn != xf - xn:
            raise DataError(f"relative value M{yn}-M{yf} on M{xn}-M{xf}: the two spreads must have equal width (A78)")
    have = set(ranks["rank"].unique())
    need = sorted({1, *(k for p in pairs for k in p)})
    for k in need:
        if k not in have:
            raise DataError(f"relative value: M{k} is not in the rank series")
    liq = {(t, d): (v, o, oa, u) for t, d, v, o, oa, u in zip(
        daily["ticker"], daily["date"], daily["px_volume"], daily["open_int"], daily["oi_available_from"],
        daily["px_unchanged"])}
    g = ranks.sort_values(["date", "rank"], kind="stable")
    rows = []
    for d, day in g.groupby("date", sort=True):
        by = {k: (t, p, a, ki) for k, t, p, a, ki in zip(day["rank"], day["ticker"], day["px_last"],
                                                         day["price_available_from"], day["known_issue"])}
        for k in need:
            if k not in by:
                raise DataError(f"data missing: M{k} is not in the rank series on {d}")
            if pd.isna(by[k][1]):
                raise DataError(f"data missing: M{k} has no price on {d}")
        if by[1][1] <= 0:
            raise DataError(f"relative value on {d}: M1 price {by[1][1]} is not a positive price")
        rows.append((d, by))
    blocks = []
    for order, (yn, yf, xn, xf) in enumerate(pairs):
        m1 = np.array([by[1][1] for _, by in rows], dtype="float64")
        y = np.array([by[yn][1] - by[yf][1] for _, by in rows], dtype="float64") * 100 / m1
        x = np.array([by[xn][1] - by[xf][1] for _, by in rows], dtype="float64") * 100 / m1
        label = f"M{yn}-M{yf} on M{xn}-M{xf}"
        on_dashboard = label not in set(dashboard_exclude)
        recs = []
        for i, (d, by) in enumerate(rows):
            a = b = e = sd = z = None
            if i >= min_prior:
                M = np.column_stack([np.ones(i), x[:i]])
                coef, *_ = np.linalg.lstsq(M, y[:i], rcond=None)
                res = y[:i] - M @ coef
                sd = float(np.sqrt(res @ res / (i - 2)))
                a, b = float(coef[0]), float(coef[1])
                e = float(y[i] - (a + b * x[i]))
                z = e / sd if round(sd, 10) > 0 else None  # 10 decimals: the shared tie rounding
            legs = [by[yn][0], by[yf][0], by[xf][0]]
            lq = []
            for t in legs:
                if (t, d) not in liq:
                    raise DataError(f"data missing: {t} has no daily row on {d}")
                lq.append(liq[(t, d)])
            fl = rv_flag(z, flag_z)
            recs.append([d, label, y[i], x[i], i, a, b, e, sd, z, fl, fl if on_dashboard else None, *legs,
                         *(q[0] for q in lq), *(q[1] for q in lq), *(q[2] for q in lq), *(bool(q[3]) for q in lq),
                         by[1][2], _label(by[yn][3], by[yf][3], by[xf][3]), i, order])
        blocks.append(pd.DataFrame(recs, columns=RV_COLUMNS + ["_row", "_series"]))
    if not blocks:
        return pd.DataFrame(columns=RV_COLUMNS)
    out = pd.concat(blocks, ignore_index=True).sort_values(["_row", "_series"], kind="stable")
    out = out[RV_COLUMNS].reset_index(drop=True)
    out["n_prior"] = out["n_prior"].astype("int64")
    for c in ("y_pct_m1", "x_pct_m1", "a", "b", "residual", "resid_sd", "zscore"):
        out[c] = out[c].astype("float64")
    for leg in RV_LEGS:
        for c in (f"volume_{leg}", f"oi_{leg}"):
            out[c] = pd.array(out[c].tolist(), dtype="Int64")
        out[f"unchanged_{leg}"] = out[f"unchanged_{leg}"].astype(bool)
    for c in ("flag", "dashboard_flag", "known_issue"):
        out[c] = out[c].astype(object)
    return out


def rv_summary(rv: pd.DataFrame, ranks: pd.DataFrame, curv: pd.DataFrame, butterflies: dict, buckets) -> dict:
    """Report-only figures (A91): share of days flagged per pair; for the front (first) pair,
    mean |z| by M1 days-to-expiry bucket; correlation of each z with its matching butterfly
    (% of M1)."""
    out = {"share_flagged": {}, "front_by_dte": {}, "corr_with_butterfly": {}}
    have = rv[rv["zscore"].notna()]
    pairs = list(dict.fromkeys(rv["pair"]))
    for p in pairs:
        g = have[have["pair"] == p]
        out["share_flagged"][p] = float(g["flag"].notna().mean()) if len(g) else float("nan")
        f = butterflies.get(p)
        if f is not None:
            zz = g.set_index("date")["zscore"]
            ff = curv[curv["butterfly"] == f].set_index("date")["fly_pct_m1"].reindex(zz.index)
            out["corr_with_butterfly"][p] = {"butterfly": f, "pearson": float(zz.corr(ff)),
                                             "spearman": float(zz.corr(ff, method="spearman")), "n": int(len(zz))}
    if pairs:
        front = have[have["pair"] == pairs[0]].set_index("date")["zscore"]
        dte = ranks[ranks["rank"] == 1].set_index("date")["days_to_expiry"].reindex(front.index)
        for lo, hi in buckets:
            s = front[(dte >= lo) & (dte <= hi)]
            out["front_by_dte"][(lo, hi)] = {"n": int(len(s)), "mean_abs_z": float(s.abs().mean()),
                                            "share_abs_z_above_2": float((s.abs() > 2).mean())}
    return out


def format_rv_section(rv: pd.DataFrame, summary: dict, flag_z: float, dashboard_exclude=()) -> str:
    L = ["== Relative value (A78, A91, A93) ==",
         f"y on x, both % of M1, OLS with intercept on prior days only (min 756); z = residual / residual sd; "
         f"flag when |z| > {flag_z} (strict).",
         "Dashboard flags exclude (diagnostic only, A93): " + (", ".join(dashboard_exclude) or "none") + ".",
         f"{len(rv):,} rows."]
    if len(rv):
        have = rv[rv["zscore"].notna()]
        L.append(f"First z: {have['date'].min() if len(have) else 'none'}.")
        for p, s in summary["share_flagged"].items():
            g = have[have["pair"] == p]
            L.append(f"  {p:16s} days with |z| > {flag_z}: {g['flag'].notna().sum():,} of {len(g):,} ({100 * s:.1f}%); "
                     f"high {(g['flag'] == 'residual high').sum():,}, low {(g['flag'] == 'residual low').sum():,}")
        L.append("Front pair, mean |z| by M1 calendar days to expiry (roll-cycle check, report only):")
        L += [f"  {lo:2d}-{hi:2d} days: n {v['n']:,}, mean |z| {v['mean_abs_z']:.4f}, |z| > 2 on "
              f"{100 * v['share_abs_z_above_2']:.1f}%" for (lo, hi), v in summary["front_by_dte"].items()]
        L.append("Correlation of z with the matching butterfly (% of M1), report only:")
        L += [f"  {p:16s} vs {c['butterfly']:13s} Pearson {c['pearson']:.4f}, Spearman {c['spearman']:.4f} (n {c['n']:,})"
              for p, c in summary["corr_with_butterfly"].items()]
        last = rv[rv["date"] == rv["date"].max()]
        L.append(f"Latest day {last['date'].iloc[0]}:")
        L += [f"  {r.pair:16s} a {r.a:.6f} b {r.b:.6f} residual {r.residual:.4f} z {r.zscore:.6f}  {r.flag or ''}"
              for r in last.itertuples()]
    return "\n".join(L)


def format_curvature_section(cv: pd.DataFrame, low: float, high: float, dashboard: str) -> str:
    L = ["== Curvature (A77, A88) ==",
         f"Rank-based butterflies P_a - 2 P_b + P_c in $/bbl and % of M1; per window, 'unusual' when the "
         f"percentile is <= {low} or >= {high} (descriptive labels). Dashboard flag: {dashboard} window.",
         f"{len(cv):,} rows."]
    if len(cv):
        for w in STAT_SUFFIXES:
            have = cv[cv[f"percentile_{w}"].notna()]
            for f, g in have.groupby("butterfly", sort=False):
                lo, hi = (g[f"flag_{w}"] == "unusual: low").sum(), (g[f"flag_{w}"] == "unusual: high").sum()
                L.append(f"  {w:9s} {f:13s} days with a percentile {len(g):,}; unusual low {lo:,}, high {hi:,} "
                         f"({100 * (lo + hi) / len(g):.1f}% of days)")
        last = cv[cv["date"] == cv["date"].max()]
        L.append(f"Latest day {last['date'].iloc[0]}:")
        L += [f"  {r.butterfly:13s} {r.fly_usd_bbl:7.2f} $/bbl  {r.fly_pct_m1:9.4f}%  expanding "
              f"{r.percentile_expanding:.6f}  rolling {r.percentile_rolling:.6f}  dashboard flag "
              f"{r.dashboard_flag or 'none'}" for r in last.itertuples()]
    return "\n".join(L)


def format_momentum_section(mom: pd.DataFrame) -> str:
    L = ["== Spread momentum (A79, A84) ==",
         "Rolled spreads (N = 5, legs fixed between rolls): change over h ICE trading days in $/bbl, and scaled "
         "by the rank-based M1 price on the window's first day (%); statistics on the scaled change.",
         f"{len(mom):,} rows."]
    if len(mom):
        last = mom[mom["date"] == mom["date"].max()]
        L.append(f"Latest day {last['date'].iloc[0]}:")
        L += [f"  {r.pair:7s} {r.horizon_days:3d}d  {r.chg_usd_bbl:8.2f} $/bbl  {r.chg_pct_m1:9.4f}%  "
              f"expanding {r.percentile_expanding:.6f} z {r.zscore_expanding:.6f}" for r in last.itertuples()]
    return "\n".join(L)


def format_extremity_section(ext: pd.DataFrame, min_prior: int, window: int) -> str:
    L = ["== Extremity (A76) ==",
         f"Percentile (mid-rank, prior values only) and z-score of each spread as % of M1; expanding (min "
         f"{min_prior}) and rolling ({window}) windows, blank below the minimum.",
         f"{len(ext):,} rows."]
    if len(ext):
        for w in WINDOWS:
            g = ext[(ext["window"] == w) & ext["percentile"].notna()]
            L.append(f"First {w} value: {g['date'].min() if len(g) else 'none'}.")
        last = ext[ext["date"] == ext["date"].max()]
        L.append(f"Latest day {last['date'].iloc[0]}:")
        L += [f"  {r.pair:7s} {r.window:9s} value {r.value:9.4f}%  percentile "
              + ("blank" if pd.isna(r.percentile) else f"{r.percentile:.6f}")
              + "  z " + ("blank" if pd.isna(r.zscore) else f"{r.zscore:.6f}") for r in last.itertuples()]
    return "\n".join(L)


def format_shape_section(shape: pd.DataFrame) -> str:
    last = shape[shape["date"] == shape["date"].max()]
    L = ["== Curve shape (A75, A76) ==",
         "Rank-based spreads, near minus far in $/bbl (A74), and as % of M1.",
         f"{shape['date'].nunique():,} days x {shape['pair'].nunique()} pairs = {len(shape):,} rows.",
         f"Latest day {last['date'].iloc[0] if len(last) else 'none'}:"]
    L += [f"  {r.pair:7s} {r.ticker_near}-{r.ticker_far}  {r.spread_usd_bbl:8.2f} $/bbl  {r.spread_pct_m1:9.4f}% of M1"
          for r in last.itertuples()]
    return "\n".join(L)
