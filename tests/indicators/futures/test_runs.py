"""PLAN L3 (A138): which Phase 4 run a verdict comes from. SYNTHETIC verdicts and pull names; the
recorded A100 run is the real config's [prereg_run]."""
from datetime import date

import pytest

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import backtest, evaluation as ev, loader, runs

from .conftest import OLD_PULL
from .test_compare_pulls import OLD_SHA256

IDS = [f"H{i}" for i in range(1, 8)]
NS = {h: ev.NOT_SUPPORTED for h in IDS}
END = date(2026, 11, 19)


@pytest.fixture(scope="module")
def cfg():
    return loader.load_config()


def lab(cfg, sha="SYNTHETICSHA", spec=None, **v):
    return runs.run_label(cfg, "SYNTHETIC.xlsx", sha, END, {**NS, **v},
                          spec_sha256=backtest.prereg_sha256(cfg) if spec is None else spec)


def test_prereg_run_section_records_a100(cfg):
    pr = cfg["prereg_run"]
    assert pr["pull"] == OLD_PULL.name and pr["sha256"] == OLD_SHA256 and pr["pull_end"] == date(2026, 10, 28)
    assert pr["verdicts"] == NS and list(pr["verdicts"]) == IDS
    assert "prereg_run" not in cfg["backtest"]  # outside the pre-registration payload


def test_prereg_sha256_unchanged(cfg):
    from .test_backtest_prereg import PREREG_SHA256
    assert backtest.prereg_sha256(cfg) == PREREG_SHA256


def test_label_kind_follows_the_pull_sha256(cfg):
    a = lab(cfg, sha=OLD_SHA256)
    assert a.kind == runs.PREREG and a.differs == []
    b = lab(cfg)
    assert b.kind == runs.EXTENDED and b.differs == [] and b.pull_end == END
    c = lab(cfg, H2=ev.INSUFFICIENT, H5=ev.OPPOSITE)
    assert c.kind == runs.EXTENDED and c.differs == ["H2", "H5"]


def test_other_hypotheses_are_labelled_not_stopped(cfg):
    """No new stop condition (Max: label only): a run testing other hypotheses than A100 is labelled."""
    spec = backtest.prereg_sha256(cfg)
    six = runs.run_label(cfg, "SYNTHETIC.xlsx", "x", END, {h: NS[h] for h in IDS[:6]}, spec_sha256=spec)
    assert not six.same_ids and six.differs == []
    assert runs.run_line(six).endswith("It tests H1, H2, H3, H4, H5, H6, not A100's H1, H2, H3, H4, H5, H6, H7: "
                                       "exploratory, for Max to decide (A138).")
    none = runs.run_label(cfg, "SYNTHETIC.xlsx", "x", END, {}, spec_sha256=spec)
    assert runs.short(none).endswith("; tests no hypothesis, not A100's H1, H2, H3, H4, H5, H6, H7 (exploratory, "
                                     "for Max to decide)")
    h8 = runs.run_label(cfg, "SYNTHETIC.xlsx", "x", END, {**NS, "H8": ev.NOT_SUPPORTED}, spec_sha256=spec)
    assert runs.verdict_phrase(h8, "H8") == ("not supported in the extended-sample check on the pull ending 19 Nov "
                                             "2026, not tested in A100, exploratory, Max decides, A138")


def test_verdict_phrases(cfg):
    assert runs.verdict_phrase(lab(cfg, sha=OLD_SHA256), "H3") == "not supported in A100, the pre-registered run"
    assert runs.verdict_phrase(lab(cfg), "H3") == ("not supported in A100, the pre-registered run, and in the "
                                                   "extended-sample check on the pull ending 19 Nov 2026")
    assert runs.verdict_phrase(lab(cfg, H3=ev.INSUFFICIENT), "H3") == (
        "not supported in A100, the pre-registered run, but insufficient evidence in the extended-sample check on "
        "the pull ending 19 Nov 2026, exploratory, Max decides, A138")
    assert runs.verdict_phrase(lab(cfg, sha=OLD_SHA256, H3=ev.INSUFFICIENT), "H3") == (
        "insufficient evidence in this build of the A100 pull but not supported as recorded in A100, exploratory, "
        "Max decides, A138")


def test_run_lines(cfg):
    assert runs.run_line(lab(cfg, sha=OLD_SHA256)) == (
        "Run: the pre-registered run (A100), on the pull ending 19 Nov 2026 (SYNTHETIC.xlsx). Every figure below "
        "is from this run.")
    assert runs.run_line(lab(cfg)) == (
        "Run: extended-sample check on the pull ending 19 Nov 2026 (SYNTHETIC.xlsx): the pre-registered "
        "specification on a longer sample, nothing tuned. It is not new confirmation: the pre-registered result is "
        "A100, on the pull ending 28 Oct 2026, and stays the headline (A138). Every figure below is from this check. "
        "Its verdicts agree with A100's for all seven hypotheses.")
    assert runs.run_line(lab(cfg, H2=ev.INSUFFICIENT)).endswith(
        "Every figure below is from this check. Its verdicts differ from those recorded in A100 for H2 (here "
        "insufficient evidence, in A100 not supported): exploratory, for Max to decide (A138).")
    assert runs.run_line(lab(cfg, sha=OLD_SHA256, H2=ev.INSUFFICIENT)).endswith(
        "Every figure below is from this run. Its verdicts differ from those recorded in A100 for H2 (here "
        "insufficient evidence, in A100 not supported): exploratory, for Max to decide (A138).")


def test_short_labels(cfg):
    assert runs.short(lab(cfg, sha=OLD_SHA256)) == "the pre-registered run (A100), pull ending 19 Nov 2026"
    assert runs.short(lab(cfg)) == ("extended-sample check, pull ending 19 Nov 2026 (same specification, nothing "
                                    "tuned; the pre-registered result is A100, pull ending 28 Oct 2026, A138)")
    assert runs.short(lab(cfg, H2=ev.INSUFFICIENT)).endswith(
        "A138); verdicts differ from A100 for H2 (exploratory, for Max to decide)")


def test_lead_labels(cfg):
    assert runs.lead_label(lab(cfg, sha=OLD_SHA256)) == "pre-registered run, A100"
    assert runs.lead_label(lab(cfg)) == "extended-sample check"


def test_prereg_run_records_the_prereg_sha256(cfg):
    from .test_backtest_prereg import PREREG_SHA256
    assert cfg["prereg_run"]["prereg_sha256"] == PREREG_SHA256


def test_another_specification_is_an_exploratory_run_on_any_pull(cfg):
    """"Same specification, nothing tuned" is printed only when the pre-registration SHA-256 matches."""
    for sha in (OLD_SHA256, "SYNTHETICSHA"):
        x = lab(cfg, sha=sha, spec="other")
        assert x.kind == runs.SPEC_DIFFERS and runs.lead_label(x) == "exploratory run"
        assert runs.run_line(x) == (
            "Run: exploratory run on the pull ending 19 Nov 2026 (SYNTHETIC.xlsx): its specification differs from the "
            "pre-registration (the pre-registration SHA-256 does not match), so none of it is a pre-registered "
            "result; exploratory, for Max to decide (A138). The pre-registered result is A100, on the pull ending "
            "28 Oct 2026, and stays the headline. Every figure below is from this run.")
        assert runs.short(x) == ("exploratory run, pull ending 19 Nov 2026 (specification differs from the "
                                 "pre-registration; the pre-registered result is A100, pull ending 28 Oct 2026, A138)")
        assert runs.verdict_phrase(x, "H3") == ("not supported in A100, the pre-registered run, and in the exploratory "
                                                "run on the pull ending 19 Nov 2026")
        assert "nothing tuned" not in runs.run_line(x) + runs.short(x)


def test_order_only_difference_is_labelled(cfg):
    rev = runs.run_label(cfg, "SYNTHETIC.xlsx", "x", END, dict(reversed(list(NS.items()))),
                         spec_sha256=backtest.prereg_sha256(cfg))
    assert rev.differs == [] and not rev.same_ids
    assert "not A100's H1, H2, H3, H4, H5, H6, H7" in runs.run_line(rev) and "agree" not in runs.run_line(rev)



# Block (g), G1 (A139): verdicts frozen in config.toml, the rerun option, the SHA-256 stop and the warning lines

def test_frozen_label_is_a100_as_recorded(cfg):
    f = runs.frozen_label(cfg)
    assert f.kind == runs.FROZEN
    assert f.verdicts == f.prereg_verdicts == dict(cfg["prereg_run"]["verdicts"]) == NS
    assert (f.pull, f.pull_end) == (f.prereg_pull, f.prereg_end) == ("bloomberg_futures_asof_2026-10-28.xlsx",
                                                                    date(2026, 10, 28))
    assert f.differs == [] and f.same_ids
    assert runs.verdict_phrase(f, "H3") == "not supported in A100, the pre-registered run"
    assert runs.rerun_warnings(f) == []


def test_frozen_label_follows_the_recorded_verdicts(cfg):
    """SYNTHETIC record: the frozen label carries whatever [prereg_run] records, never a computed result."""
    c = {**cfg, "prereg_run": {**cfg["prereg_run"], "verdicts": {**NS, "H4": ev.INSUFFICIENT}}}
    f = runs.frozen_label(c)
    assert f.verdicts["H4"] == f.prereg_verdicts["H4"] == ev.INSUFFICIENT
    assert runs.verdict_phrase(f, "H4") == "insufficient evidence in A100, the pre-registered run"


def test_check_spec_stops_on_another_prereg_sha256(cfg):
    """Q4 (A139): every build stops when [backtest] is not A100's pre-registration."""
    runs.check_spec(cfg, backtest.prereg_sha256(cfg))  # A100's: no error
    with pytest.raises(DataError, match=r"pre-registration SHA-256 .*is not A100's.*new pre-registration"):
        runs.check_spec(cfg, "SYNTHETIC-other-sha")


def test_rerun_warnings(cfg):
    """Q3 (A139): a warning line when a rerun finds a hypothesis supported or a verdict differing from A100."""
    assert runs.rerun_warnings(lab(cfg)) == []
    assert runs.rerun_warnings(lab(cfg, sha=OLD_SHA256)) == []
    w = runs.rerun_warnings(lab(cfg, H2=ev.SUPPORTED))
    assert w == [
        "WARNING: the Phase 4 rerun (the extended-sample check on the pull ending 19 Nov 2026) finds H2 supported: "
        "exploratory, Max decides (A138); the assessments use A100's frozen verdicts (A139).",
        "WARNING: the Phase 4 rerun (the extended-sample check on the pull ending 19 Nov 2026) gives verdicts that "
        "differ from A100 for H2 (here supported, in A100 not supported): exploratory, Max decides (A138); the "
        "assessments use A100's frozen verdicts (A139)."]
    w2 = runs.rerun_warnings(lab(cfg, sha=OLD_SHA256, H5=ev.INSUFFICIENT, H6=ev.OPPOSITE))
    assert w2 == [
        "WARNING: the Phase 4 rerun (this build of the A100 pull) gives verdicts that differ from A100 for H5, H6 "
        "(H5 here insufficient evidence, in A100 not supported; H6 here opposite to prediction, not supported, in "
        "A100 not supported): exploratory, Max decides (A138); the assessments use A100's frozen verdicts (A139)."]
    for line in w + w2:
        assert line.startswith("WARNING: ") and "\n" not in line


def test_check_spec_stops_when_the_record_is_missing(cfg):
    c = {k: v for k, v in cfg.items() if k != "prereg_run"}
    with pytest.raises(DataError, match=r"\[prereg_run\] is missing"):
        runs.check_spec(c, backtest.prereg_sha256(cfg))


def test_tagged_phrase_for_a_hypothesis_only_one_run_tests(cfg):
    """G2 (A139): unreachable through the build (the Q4 stop fixes the hypotheses), but the tags still say it."""
    six = runs.run_label(cfg, "S.xlsx", "x", END, {h: NS[h] for h in IDS[:6]}, spec_sha256=backtest.prereg_sha256(cfg))
    assert runs.tagged_phrase(six, "H7") == "not supported in A100, not tested in the check, exploratory, Max decides, A138"
    h8 = lab(cfg, H8=ev.INSUFFICIENT)
    assert runs.tagged_phrase(h8, "H8") == ("insufficient evidence in the check, not tested in A100, exploratory, "
                                            "Max decides, A138")
    assert runs.tagged_phrase(lab(cfg), "H1") == "not supported in A100 and in the check"
    assert runs.tagged_phrase(runs.frozen_label(cfg), "H1") == "not supported in A100"


def test_tagged_phrase_stops_for_a_hypothesis_neither_run_tests(cfg):
    with pytest.raises(DataError, match="H9 is tested in neither"):
        runs.tagged_phrase(lab(cfg), "H9")
