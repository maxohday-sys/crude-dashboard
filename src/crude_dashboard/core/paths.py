"""Project and data locations. data/ is gitignored and may be absent."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"


def raw_dir(source: str) -> Path:
    """data/raw/<source>/ for a single-component source name."""
    if not source or source in (".", "..") or "/" in source or "\\" in source:
        raise ValueError(f"invalid source name: {source!r}")
    return RAW_DIR / source
