"""Build the inventory output tables in data/processed/ (derived, gitignored).

Run: PYTHONPATH=src python -m crude_dashboard.indicators.inventory.build
Both sources validate first (the WPSR checks of I1.1 and the JODI checks of I1.3); nothing is
written if either raises DataError. Writes inventory_series.csv and inventory_levels.csv
(I2.1), inventory_extremity.csv (I2.2, I2.3) and inventory_headline.csv (I2.4). Every file is
scanned for direction words first (A111), then every .tmp written, then all replaced; na_rep "", "\\n" line endings, so a
rerun on the same raw files is byte-identical.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from crude_dashboard.core import paths
from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.inventory import extremity, headline, jodi, levels, loader, validation, wordscan


def write_all(files: dict, out_dir: Path, cfg: dict) -> None:
    """Scan every file for direction words (A111), then write every .tmp, then replace all."""
    wordscan.scan(files, cfg)                     # raises DataError before anything is written
    out_dir.mkdir(parents=True, exist_ok=True)
    tmps = []
    for name, df in files.items():
        path = out_dir / name
        tmp = path.with_name(path.name + ".tmp")
        df.to_csv(tmp, index=False, na_rep="", lineterminator="\n")
        tmps.append((tmp, path))
    for tmp, path in tmps:
        tmp.replace(path)


def write_outputs(lev: pd.DataFrame, ser: pd.DataFrame, out_dir: Path, cfg: dict,
                  ext: pd.DataFrame | None = None, head: pd.DataFrame | None = None) -> None:
    files = {cfg["levels"]["series_file"]: ser, cfg["levels"]["levels_file"]: lev}
    if ext is not None:
        files[cfg["extremity"]["file"]] = ext
    if head is not None:
        files[cfg["headline"]["file"]] = head
    write_all(files, out_dir, cfg)


def run(out_dir: Path | None = None, cfg: dict | None = None, wpsr=None, jodi_res=None) -> Path:
    cfg = cfg or loader.load_config()
    levels.check_config(cfg)
    out_dir = Path(out_dir) if out_dir is not None else paths.PROCESSED_DIR
    w = wpsr or validation.run(cfg)              # raises DataError before anything is written
    rel = sorted({f.release_date for f in w.files})
    if len(rel) != 1:
        raise DataError(f"WPSR series files carry different release dates {rel}; refresh them together")
    vintage = rel[0]
    j = jodi_res or jodi.run(cfg)                # raises DataError before anything is written
    wide = w.extra["wide"]
    lev_w = levels.wpsr_levels(wide, w.availability, w.labels, vintage, cfg)
    lev_j = levels.jodi_levels(j.stocks, j.download_date, j.latest_month, cfg)
    lev = pd.concat([lev_w, lev_j], ignore_index=True).sort_values(["series_id", "data_date"], ignore_index=True)
    names = {s.series_id: s.name for s in w.series}
    names[w.derived.series_id] = w.derived.name
    ser = levels.series_table(lev, names, cfg)
    ext = extremity.compute(lev, ser, cfg)
    head = headline.headline(ext, lev, cfg)
    write_outputs(lev, ser, out_dir, cfg, ext, head)
    return out_dir


def main() -> None:
    out = run()
    print(f"wrote inventory_series.csv, inventory_levels.csv, inventory_extremity.csv and "
          f"inventory_headline.csv to {out}")


if __name__ == "__main__":
    main()
