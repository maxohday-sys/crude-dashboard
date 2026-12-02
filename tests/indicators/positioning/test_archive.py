"""Weekly download copies live in data/raw/ice_cot_archive/; the loader never reads them."""
import builtins
import shutil
from pathlib import Path

from crude_dashboard.indicators.positioning import loader

from .conftest import FIXTURE_DIR, RAW_COT_DIR


def record_opens(monkeypatch):
    opened = []
    real_open = builtins.open

    def spy(file, *args, **kwargs):
        opened.append(Path(file).resolve())
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    return opened


def assert_only_source_csvs(opened, src, archive):
    """Data files come only from src itself; nothing at all from the archive."""
    csvs = [p for p in opened if p.suffix == ".csv"]
    assert csvs and all(p.parent == src.resolve() for p in csvs), csvs
    assert not [p for p in opened if archive.resolve() in p.parents], opened


def test_config_source_is_not_archive(cfg):
    assert cfg["source_dir"] == "ice_cot"


def test_loader_ignores_archive_and_subfolders(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    src, archive = raw / "ice_cot", raw / "ice_cot_archive"
    (src / "old").mkdir(parents=True)
    archive.mkdir()
    shutil.copy(FIXTURE_DIR / "COTHist2011.csv", src / "COTHist2011.csv")
    # would break the load if read: wrong layout, duplicate year, unexpected names
    for p in (archive / "COTHist2011.csv", archive / "COTHist2026_2026-10-23.csv",
              src / "old" / "COTHist2012.csv"):
        p.write_text("not,a,cot,file\n")
    opened = record_opens(monkeypatch)
    res = loader.load(src)
    assert len(res.futonly) == 1
    assert_only_source_csvs(opened, src, archive)
