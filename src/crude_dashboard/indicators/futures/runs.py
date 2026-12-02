"""Which Phase 4 run a verdict comes from (PLAN L3; decided by Max 21 Nov 2026, A138).

The pre-registered run is A100, on the pull recorded in config.toml [prereg_run] (outside
[backtest], so the pre-registration SHA-256 is unchanged). A build on that pull (same SHA-256)
is the pre-registered run; a build on any other pull is an "extended-sample check": the same
specification, nothing tuned, never new confirmation; a build whose pre-registration SHA-256
differs from A100's is an "exploratory run" on any pull. A verdict that differs from A100's
recorded verdict is labelled exploratory, for Max to decide.
Block (g) (A139): the backtest reruns only with --rerun-backtest. An ordinary build has no rerun
and uses frozen_label: A100's verdicts as recorded in [prereg_run]. Every build stops when the
[backtest] pre-registration SHA-256 is not A100's (check_spec, Q4), so through the build the
"exploratory run" label can no longer appear; it stays as defence in depth (backtest.py refuses
any other label for changed settings). A rerun that finds a hypothesis supported or a verdict
differing from A100 gives warning lines (rerun_warnings, Q3), never a stop.
Used by backtest.py, assessments.py and build.py; built by the futures build:
PYTHONPATH=src python -m crude_dashboard.indicators.futures.build (add --rerun-backtest to rerun Phase 4)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from crude_dashboard.core.errors import DataError
from crude_dashboard.indicators.futures import evaluation as ev


PREREG = "pre-registered run"
EXTENDED = "extended-sample check"
SPEC_DIFFERS = "exploratory run"  # the pre-registration SHA-256 does not match: never "nothing tuned"
FROZEN = "A100 as recorded"      # no rerun on this build: [prereg_run]'s verdicts (A139)
NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
EXPLORATORY = "exploratory, for Max to decide (A138)"


@dataclass(frozen=True)
class RunLabel:
    kind: str              # PREREG, EXTENDED, SPEC_DIFFERS or FROZEN
    pull: str              # this build's pull file name
    pull_end: date         # this build's pull end date
    prereg_pull: str
    prereg_end: date
    prereg_verdicts: dict  # A100's recorded verdicts, hypothesis id -> verdict
    verdicts: dict         # this build's verdicts

    @property
    def differs(self) -> list:
        """Hypotheses tested in both runs whose verdicts differ."""
        return [h for h, v in self.verdicts.items() if h in self.prereg_verdicts and v != self.prereg_verdicts[h]]

    @property
    def same_ids(self) -> bool:
        """True when this run tests exactly A100's hypotheses, in the same order."""
        return list(self.verdicts) == list(self.prereg_verdicts)


def run_label(cfg: dict, pull: str, sha256: str, pull_end: date, verdicts: dict, *, spec_sha256: str) -> RunLabel:
    """The label of a build's Phase 4 run from its pull's SHA-256, its pre-registration SHA-256
    (backtest.prereg_sha256) and the recorded A100 run: a specification that differs from A100's is an
    exploratory run whatever the pull; otherwise A100's pull is the pre-registered run and any other an
    extended-sample check. Labels only: nothing is stopped (Max: no build change)."""
    pr = cfg["prereg_run"]
    rec = dict(pr["verdicts"])
    if spec_sha256 != pr["prereg_sha256"]:
        kind = SPEC_DIFFERS
    else:
        kind = PREREG if sha256 == pr["sha256"] else EXTENDED
    return RunLabel(kind, pull, pull_end, pr["pull"], pr["pull_end"], rec, dict(verdicts))


def check_spec(cfg: dict, spec_sha256: str) -> None:
    """Q4 (A139): every build, ordinary or --rerun-backtest, stops when the [backtest] pre-registration SHA-256
    (backtest.prereg_sha256) is not A100's, because every build attaches A100's frozen verdicts to the assessments."""
    if "prereg_run" not in cfg:
        raise DataError("config.toml [prereg_run] is missing: the frozen A100 record every build uses (A138, A139)")
    want = cfg["prereg_run"]["prereg_sha256"]
    if spec_sha256 != want:
        raise DataError(f"the [backtest] pre-registration SHA-256 {spec_sha256} is not A100's ({want}): changed "
                        "hypotheses need a new pre-registration with its own SHA-256 and A-number, not a label on "
                        "A100's (A139)")


def frozen_label(cfg: dict) -> RunLabel:
    """The label of an ordinary build (A139): no rerun; the verdicts are A100's as recorded in [prereg_run]."""
    pr = cfg["prereg_run"]
    rec = dict(pr["verdicts"])
    return RunLabel(FROZEN, pr["pull"], pr["pull_end"], pr["pull"], pr["pull_end"], rec, dict(rec))


def _d(x) -> str:
    return f"{pd.Timestamp(x):%d %b %Y}"


def _check(lab: RunLabel) -> str:
    return f"the {lab.kind} on the pull ending {_d(lab.pull_end)}"


def where_differs(lab: RunLabel) -> str:
    """Where a differing verdict comes from, for a sentence."""
    return "this build of the A100 pull" if lab.kind == PREREG else _check(lab)


def verdict_phrase(lab: RunLabel, h: str) -> str:
    """One hypothesis's verdict with the run it comes from, for the assessment notes."""
    v = lab.verdicts[h]
    if h not in lab.prereg_verdicts:
        return f"{v} in {where_differs(lab)}, not tested in A100, exploratory, Max decides, A138"
    a = lab.prereg_verdicts[h]
    if lab.kind in (PREREG, FROZEN):
        if h not in lab.differs:
            return f"{v} in A100, the pre-registered run"
        return f"{v} in this build of the A100 pull but {a} as recorded in A100, exploratory, Max decides, A138"
    if h not in lab.differs:
        return f"{a} in A100, the pre-registered run, and in {_check(lab)}"
    return f"{a} in A100, the pre-registered run, but {v} in {_check(lab)}, exploratory, Max decides, A138"


# G2 (A139): the relative-value note defines each run once (runs_defined), then uses short tags (tagged_phrase)
TAGS = {PREREG: "this build", EXTENDED: "the check", SPEC_DIFFERS: "the exploratory run", FROZEN: "this build"}
TAG_EXPLORATORY = "exploratory, Max decides, A138"


def runs_defined(lab: RunLabel) -> str:
    """The sentence that defines the runs a note's tags name, once (G2, A139)."""
    a = f"A100 = the pre-registered Phase 4 run (pull ending {_d(lab.prereg_end)}"
    if lab.kind == FROZEN:
        return f"Run: {a}; not rerun on this build, verdicts as recorded in config.toml, A139)."
    if lab.kind == PREREG:
        if not lab.differs and lab.same_ids:
            return f"Run: {a}), rerun on this build."
        return f"Runs: {a}), as recorded in config.toml; this build = its rerun on the same pull."
    if lab.kind == EXTENDED:
        return (f"Runs: {a}); check = the extended-sample check (pull ending {_d(lab.pull_end)}; same specification, "
                "nothing tuned, not new confirmation, A138).")
    return (f"Runs: {a}); exploratory run = the run on the pull ending {_d(lab.pull_end)}, whose specification "
            "differs from the pre-registration (A138).")


def tagged_phrase(lab: RunLabel, h: str) -> str:
    """One hypothesis's verdict with the short run tags runs_defined introduces (G2, A139)."""
    tag = TAGS[lab.kind]
    if h not in lab.prereg_verdicts and h not in lab.verdicts:
        raise DataError(f"{h} is tested in neither A100 nor {tag}")
    if h not in lab.prereg_verdicts:
        return f"{lab.verdicts[h]} in {tag}, not tested in A100, {TAG_EXPLORATORY}"
    a = lab.prereg_verdicts[h]
    if h not in lab.verdicts:
        return f"{a} in A100, not tested in {tag}, {TAG_EXPLORATORY}"
    # one run named (an ordinary build, or a rerun on A100's pull that agrees): the tag is A100 alone
    if lab.kind == FROZEN or (lab.kind == PREREG and not lab.differs and lab.same_ids):
        return f"{a} in A100"
    if h not in lab.differs:
        return f"{a} in A100 and in {tag}"
    return f"{a} in A100 but {lab.verdicts[h]} in {tag}, {TAG_EXPLORATORY}"


def _differ_sentence(lab: RunLabel) -> str:
    hs = lab.differs
    return (f"Its verdicts differ from those recorded in A100 for {', '.join(hs)} ("
            + "; ".join(f"{'' if len(hs) == 1 else h + ' '}here {lab.verdicts[h]}, in A100 {lab.prereg_verdicts[h]}"
                        for h in hs) + f"): {EXPLORATORY}.")


def run_line(lab: RunLabel) -> str:
    """The backtest report's run line (A102 report, PLAN L3)."""
    if lab.kind == PREREG:
        s = (f"Run: the pre-registered run (A100), on the pull ending {_d(lab.pull_end)} ({lab.pull}). Every figure "
             "below is from this run.")
    elif lab.kind == SPEC_DIFFERS:
        s = (f"Run: exploratory run on the pull ending {_d(lab.pull_end)} ({lab.pull}): its specification differs "
             "from the pre-registration (the pre-registration SHA-256 does not match), so none of it is a "
             f"pre-registered result; {EXPLORATORY}. The pre-registered result is A100, on the pull ending "
             f"{_d(lab.prereg_end)}, and stays the headline. Every figure below is from this run.")
    else:
        s = (f"Run: extended-sample check on the pull ending {_d(lab.pull_end)} ({lab.pull}): the pre-registered "
             "specification on a longer sample, nothing tuned. It is not new confirmation: the pre-registered "
             f"result is A100, on the pull ending {_d(lab.prereg_end)}, and stays the headline (A138). Every figure "
             "below is from this check.")
        if not lab.differs and lab.same_ids:
            n = len(lab.verdicts)
            return s + f" Its verdicts agree with A100's for all {NUMBER_WORDS.get(n, str(n))} hypotheses."
    s += " " + _differ_sentence(lab) if lab.differs else ""
    return s + (" " + _ids_sentence(lab) if not lab.same_ids else "")


def _ids_sentence(lab: RunLabel) -> str:
    return (f"It tests {', '.join(lab.verdicts) or 'no hypothesis'}, not A100's {', '.join(lab.prereg_verdicts)}: "
            f"{EXPLORATORY}.")


def short(lab: RunLabel) -> str:
    """The run in a few words, for the validation report's Phase 4 section."""
    if lab.kind == PREREG:
        s = f"the pre-registered run (A100), pull ending {_d(lab.pull_end)}"
    elif lab.kind == SPEC_DIFFERS:
        s = (f"exploratory run, pull ending {_d(lab.pull_end)} (specification differs from the pre-registration; "
             f"the pre-registered result is A100, pull ending {_d(lab.prereg_end)}, A138)")
    else:
        s = (f"extended-sample check, pull ending {_d(lab.pull_end)} (same specification, nothing tuned; the "
             f"pre-registered result is A100, pull ending {_d(lab.prereg_end)}, A138)")
    if lab.differs:
        s += f"; verdicts differ from A100 for {', '.join(lab.differs)} (exploratory, for Max to decide)"
    if not lab.same_ids:
        s += (f"; tests {', '.join(lab.verdicts) or 'no hypothesis'}, not A100's {', '.join(lab.prereg_verdicts)} "
              "(exploratory, for Max to decide)")
    return s


WARN_TAIL = "exploratory, Max decides (A138); the assessments use A100's frozen verdicts (A139)."


def rerun_warnings(lab: RunLabel) -> list:
    """Q3 (A139): one warning line when a rerun finds any hypothesis supported, one when any verdict differs from
    A100's recorded one; none for an ordinary build (no rerun). The build never stops on either."""
    if lab.kind == FROZEN:
        return []
    head = f"WARNING: the Phase 4 rerun ({where_differs(lab)})"
    out = []
    sup = [h for h, v in lab.verdicts.items() if v == ev.SUPPORTED]
    if sup:
        out.append(f"{head} finds {', '.join(sup)} supported: {WARN_TAIL}")
    hs = lab.differs
    if hs:
        out.append(f"{head} gives verdicts that differ from A100 for {', '.join(hs)} ("
                   + "; ".join(f"{'' if len(hs) == 1 else h + ' '}here {lab.verdicts[h]}, in A100 "
                               f"{lab.prereg_verdicts[h]}" for h in hs) + f"): {WARN_TAIL}")
    return out


def lead_label(lab: RunLabel) -> str:
    """The label in the backtest report's verdict line."""
    return "pre-registered run, A100" if lab.kind == PREREG else lab.kind
