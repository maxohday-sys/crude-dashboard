"""TOML config loading."""
import tomllib
from pathlib import Path


def load_toml(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)
