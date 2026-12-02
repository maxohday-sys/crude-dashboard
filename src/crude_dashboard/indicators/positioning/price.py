"""EIA Brent spot price for Phase 4 outcomes: where positioning finds the file.

The loader and the file layout live in core (core/sources/eia_spot.py); this module
only resolves the path from positioning's config. Never data/raw/price_archive/ (A30).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.sources import eia_spot
from crude_dashboard.indicators.positioning.loader import load_config


def price_path(pcfg: dict) -> Path:
    return paths.raw_dir(pcfg["source_dir"]) / pcfg["file"]


def load_prices(path: Path | None = None, pcfg: dict | None = None) -> pd.DataFrame:
    pcfg = pcfg or load_config()["price"]
    return eia_spot.load_prices(Path(path) if path is not None else price_path(pcfg))
