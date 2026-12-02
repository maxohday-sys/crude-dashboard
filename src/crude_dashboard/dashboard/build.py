"""Build the dashboard page v1: read the output files, check, write static HTML (A114).

Run: PYTHONPATH=src python -m crude_dashboard.dashboard.build && open data/processed/dashboard/index.html
Options: --today YYYY-MM-DD (default: today), --processed DIR (default data/processed/),
--out DIR (default data/processed/dashboard/). Reads the indicators' output files only and
recomputes nothing. Stops and writes nothing when --today is before an indicator's latest
available_from (look-ahead), or when the word scan finds a listed word in the page's own
text (A118). Otherwise writes index.html and one detail page per built indicator, all to
<name>.tmp first, then replaces them; a rerun with the same files and --today is byte-identical.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from crude_dashboard.core import paths
from crude_dashboard.dashboard import detail, model, notes, page, render, summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the dashboard page from the indicator output files.")
    parser.add_argument("--today", type=date.fromisoformat, default=None, help="page date, YYYY-MM-DD")
    parser.add_argument("--processed", type=Path, default=paths.PROCESSED_DIR)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    out = args.out or args.processed / "dashboard"
    cfg = model.load_config()
    try:
        p = page.build_page(args.processed, cfg, args.today or date.today())
    except page.LookAheadError as e:
        print(f"BUILD FAILED: {e}", file=sys.stderr)
        return 1
    details = detail.build_details(args.processed, cfg, p)
    summaries = summary.build_summaries(args.processed, cfg, p)  # Details pages only (block h, A140)
    hits = notes.scan(p, cfg) + notes.scan_details(details) + notes.scan_summaries(summaries)
    if hits:
        print("BUILD FAILED: the word scan found listed words in the page's own text:\n  " + "\n  ".join(hits),
              file=sys.stderr)
        return 1
    files = render.render_all(p, details, cfg, summaries)
    out.mkdir(parents=True, exist_ok=True)
    for name, html in files.items():  # every file written first, then all replaced
        (out / (name + ".tmp")).write_text(html, encoding="utf-8", newline="\n")
    for name in files:
        (out / (name + ".tmp")).replace(out / name)
    print(f"wrote {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
