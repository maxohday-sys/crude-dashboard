"""Direction-word scan of the inventory outputs (spec "Word scan", as A111 and A118).

Every column name and every text value of every output file is searched with config
[wordscan] pattern (A111's word list, case-insensitive). The only exemptions are config
[[wordscan.exempt]] entries, each a file, a column and a value: a cell equal to that value in
that column of that file (Max, A150: column names are never exempt; a name holding a listed
word is renamed). Any hit raises DataError naming the file, the column and the text, so the
build writes nothing.
"""
from __future__ import annotations

import re

import pandas as pd

from crude_dashboard.core.errors import DataError


def scan(files: dict, cfg: dict) -> None:
    """files: {file name: DataFrame}."""
    w = cfg["wordscan"]
    pat = re.compile(w["pattern"], re.I)
    for x in w["exempt"]:
        if set(x) != {"file", "column", "value"}:
            raise DataError(f"[[wordscan.exempt]] entry {x} must have exactly file, column and value")
    values = {(x["file"], x["column"], x["value"]) for x in w["exempt"]}
    for name, df in files.items():
        for col in df.columns:
            if pat.search(str(col)):
                raise DataError(f"{name}: column name {col!r} contains a direction word (A111)")
            s = df[col]
            if s.dtype != object and not pd.api.types.is_string_dtype(s):
                continue
            for v in pd.unique(s.dropna()):
                text = str(v)
                if (name, col, text) in values:
                    continue
                m = pat.search(text)
                if m:
                    raise DataError(f"{name}: column {col!r} value {text[:120]!r} contains the direction "
                                    f"word {m.group(0)!r} (A111)")
