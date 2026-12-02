from pathlib import Path

import pytest

from crude_dashboard.core import config, paths


def test_project_root_contains_claude_md():
    assert (paths.PROJECT_ROOT / "CLAUDE.md").is_file()


def test_data_locations():
    assert paths.RAW_DIR == paths.PROJECT_ROOT / "data" / "raw"
    assert paths.PROCESSED_DIR == paths.PROJECT_ROOT / "data" / "processed"
    assert paths.raw_dir("ice_cot") == paths.RAW_DIR / "ice_cot"


def test_raw_dir_rejects_path_tricks():
    for bad in ["", "../x", "a/b", "."]:
        with pytest.raises(ValueError):
            paths.raw_dir(bad)


def test_load_toml(tmp_path: Path):
    p = tmp_path / "c.toml"
    p.write_text('a = 1\n[b]\nc = ["x", "y"]\n')
    assert config.load_toml(p) == {"a": 1, "b": {"c": ["x", "y"]}}


def test_load_toml_missing_file_fails(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        config.load_toml(tmp_path / "nope.toml")
