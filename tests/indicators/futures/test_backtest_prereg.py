"""P4.0 pre-registration (A95, A96): the [backtest] config block is fixed before any
forward return is computed. Its SHA-256 is pinned here, so any later change shows.
Reads only config.toml and requirements.txt (no market data)."""
import importlib.metadata
import tomllib
from datetime import date
from pathlib import Path

import pytest

from crude_dashboard.indicators.futures import backtest, loader

PREREG_SHA256 = "255c7d9f433c4b6a8be70a174a376ce77fb8ffebc8100fbf8fb2947872dd3e40"
REQUIREMENTS = Path(__file__).resolve().parents[3] / "requirements.txt"


def bt():
    return loader.load_config()["backtest"]


def test_prereg_sha256_pinned():
    assert backtest.prereg_sha256(loader.load_config()) == PREREG_SHA256


def test_hash_ignores_comments():
    text = loader.CONFIG_PATH.read_text()
    commented = text.replace("[backtest]\n", "[backtest]\n# an added comment\n", 1)
    assert commented != text
    assert backtest.prereg_sha256(tomllib.loads(commented)) == backtest.prereg_sha256(tomllib.loads(text))


@pytest.mark.parametrize("change", [
    lambda c: c["backtest"].update(shuffle_draws=1000),
    lambda c: c["backtest"]["hypotheses"][1].update(predicted_sign=1),
    lambda c: c["backtest"].update(exclude_start=date(2020, 2, 1)),
    lambda c: c["backtest"]["secondary"][0]["series"].pop(),
    lambda c: c["signals"].update(rv_flag_z=2.5),
    lambda c: c["signals"].update(min_prior=500),
    lambda c: c["signals"].update(unusual_high=0.95),
    lambda c: c["returns"].update(roll_days_before_expiry=2),
])
def test_hash_changes_with_any_value(change):
    cfg = loader.load_config()
    a = backtest.prereg_sha256(cfg)
    change(cfg)
    assert backtest.prereg_sha256(cfg) != a


def test_family_of_seven_one_primary_each():
    h = bt()["hypotheses"]
    assert [x["id"] for x in h] == [f"H{i}" for i in range(1, 8)]
    assert bt()["family_size"] == 7 == len(h)
    assert {x["kind"] for x in h} == {"continuous", "event"}
    assert all(x["predicted_sign"] in (1, -1) for x in h)


def test_decided_values():
    b = bt()
    assert b["primary_horizon"] == 20 and b["context_horizons"] == [1, 5, 10, 40, 60]   # A91
    assert (b["shuffle_draws"], b["family_alpha"]) == (10000, 0.05)                     # D6
    assert b["min_nonoverlap"] == 8                                                       # spec
    assert (b["cost_ticks_per_side"], b["cost_ticks_sensitivity"], b["tick_usd_bbl"]) == (1.0, [0.5, 2.0], 0.01)  # D7
    assert b["exchange_fee_usd_bbl_per_side"] == ""                                       # D7: unconfirmed
    assert b["extra_spread_pairs"] == [[2, 3], [6, 9], [9, 12]]                           # A88 item 6
    hs = {x["id"]: x for x in b["hypotheses"]}
    assert (hs["H4"]["series"], hs["H5"]["series"]) == ("M5-2M6+M7", "M3-M6 on M6-M9")   # D2
    assert hs["H2"]["window"] == hs["H4"]["window"] == "rolling"                          # A91
    assert hs["H6"]["signal_horizons"] == [20, 60]                                        # D2, A81
    assert (b["exclude_start"], b["exclude_end"]) == (date(2020, 3, 1), date(2020, 6, 30))
    assert (b["shuffle_seed"], b["median_split"]) == (20261118, 0.5)
    assert (b["a62_rule_change"], b["a62_year"]) == ([date(2016, 1, 14), date(2016, 1, 29)], 2020)  # A62


# (id, kind, signal, series, target, predicted_sign) per A81, A91 and D2 (A95)
EXPECTED = [("H1", "continuous", "curve_shape", "M1-M6", "M1", 1),
            ("H2", "event", "extremity", "M1-M6", "M1-M6", -1),
            ("H3", "continuous", "spread_momentum", "M1-M6", "M1-M6", 1),
            ("H4", "event", "curvature", "M5-2M6+M7", "M5-2M6+M7", -1),
            ("H5", "event", "relative_value", "M3-M6 on M6-M9", "residual", -1),
            ("H6", "event", "price_momentum", "M1", "M1", 1),
            ("H7", "continuous", "price_momentum", "M1-M12", "M1-M12", 1)]


def test_each_hypothesis_against_a81_and_d2():
    got = [(x["id"], x["kind"], x["signal"], x["series"], x["target"], x["predicted_sign"]) for x in bt()["hypotheses"]]
    assert got == EXPECTED
    hs = {x["id"]: x for x in bt()["hypotheses"]}
    assert hs["H3"]["signal_horizon"] == hs["H7"]["signal_horizon"] == 20                 # A81: 20-day signals
    assert "signal_horizon" not in hs["H1"]


def test_event_thresholds_equal_the_phase3_flags():
    sc = loader.load_config()["signals"]
    hs = {x["id"]: x for x in bt()["hypotheses"]}
    for h in ("H2", "H4"):
        assert (hs[h]["low"], hs[h]["high"]) == (sc["unusual_low"], sc["unusual_high"]) == (0.10, 0.90)
    assert sc["rv_flag_z"] == 2.0 and loader.load_config()["returns"]["roll_days_before_expiry"] == 5


def test_statsmodels_pinned_and_installed():
    lines = REQUIREMENTS.read_text().splitlines()
    pin = [x for x in lines if x.startswith("statsmodels")]
    assert pin == ["statsmodels==0.14.0"]                                                 # D9
    assert importlib.metadata.version("statsmodels") == "0.14.0"
