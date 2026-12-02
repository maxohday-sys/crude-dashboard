"""Point-in-time percentile and z-score of each value against its prior values only.

For row t the history is the non-blank values in rows before t (the current row is
excluded): all of them (expanding) or exactly the last `window` of them (rolling).
- percentile = (prior below + 0.5 * prior tied) / n, on 0..1, comparing values
  rounded to `decimals` places so float noise cannot break a tie;
- zscore = (value - mean(prior)) / std(prior, ddof=1), two-pass on the window;
  blank when the rounded prior values are all equal.
Blank when the current value is blank or there are fewer than the minimum prior values.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _as_float(values) -> np.ndarray:
    s = pd.Series(values)
    if pd.api.types.is_extension_array_dtype(s.dtype):
        return s.astype("Float64").to_numpy(dtype="float64", na_value=np.nan)
    return s.to_numpy(dtype="float64")


def prior_stats(values, min_prior: int = 156, window: int | None = None,
                decimals: int = 10) -> pd.DataFrame:
    """DataFrame with n_prior (Int64), percentile and zscore (float64), one row per value."""
    if min_prior < 2:
        raise ValueError("min_prior must be >= 2 (sample standard deviation)")
    if window is not None and window < 2:
        raise ValueError("window must be >= 2")
    need = window if window is not None else min_prior

    x = _as_float(values)
    n_rows = len(x)
    present = ~np.isnan(x)
    v = x[present]  # non-blank values in time order
    k = np.concatenate([[0], np.cumsum(present)[:-1]]) if n_rows else np.zeros(0, int)  # non-blank before t
    j = np.arange(len(v))
    in_window = j[None, :] < k[:, None]
    if window is not None:
        in_window &= j[None, :] >= (k - window)[:, None]
    n_prior = in_window.sum(axis=1)

    # prior-value matrix: row t holds its window, NaN elsewhere
    w = np.where(in_window, v[None, :], np.nan)
    wr = np.round(w, decimals)
    xr = np.round(x, decimals)[:, None]
    below = (wr < xr).sum(axis=1)
    ties = (wr == xr).sum(axis=1)

    ok = present & (n_prior >= need)
    pct = np.full(n_rows, np.nan)
    pct[ok] = (below[ok] + 0.5 * ties[ok]) / n_prior[ok]

    z = np.full(n_rows, np.nan)
    if ok.any():
        wo = w[ok]
        mean = np.nanmean(wo, axis=1)
        sd = np.nanstd(wo, axis=1, ddof=1)
        constant = np.nanmax(wr[ok], axis=1) == np.nanmin(wr[ok], axis=1)
        zo = np.where(constant | (sd == 0), np.nan, (x[ok] - mean) / np.where(sd == 0, 1.0, sd))
        z[ok] = zo

    return pd.DataFrame({
        "n_prior": pd.array(n_prior, dtype="Int64"),
        "percentile": pct,
        "zscore": z,
    })
