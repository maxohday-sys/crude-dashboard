"""Dashboard page v1: one-line notes from fixed templates, and the word scan (A118).

- note_for: a card's one-line note, from the templates in config [notes], slots filled from
  the card's fields only (file values, rounded for display). A stale card gets the stale
  prefix; a card that is not available or has data missing shows its fixed problem text.
- scan: the A111 direction-word list applied to every text the page writes itself (card
  names, labels, statuses, flags, freshness, problems, notes, secondary labels and problems,
  header, strip, contradictions panel). Only the indicator-written values embedded in each
  text are masked (P7, P8): a strip line's curve state readings, the futures evidence (the
  directional reading and its items) and the file values a problem text records as its
  own (model.Problem.values); nothing else, so quotes or apostrophes never mask page words.
  The positioning evidence is skipped only when it equals an exact string in config [scan]
  exempt (P10, "not tested for prediction"); otherwise it is scanned whole.
No HTML here. Imports core and this package only.
"""
from __future__ import annotations

import re
from datetime import date

from crude_dashboard.dashboard import model

# The A111 list (tests/indicators/positioning/test_headline.py), the same pattern.
DIRECTION = re.compile(
    r"bull|bear|\bbuy|\bsell|neutral|direction|upside|downside|signal|predict|forecast|expect|tighten|loosen|"
    r"crowd|overbought|oversold|go long|go short|squeez|contrarian|rally|\brise|\brising|\bfall(ing|s)?\b|"
    r"risk[- ]?on|risk[- ]?off|bias|capitulat|revers|stretched|\bcover", re.I)
MASK = "<indicator text>"


def day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def fmt_pct(pct: float, flag: str, cfg: dict) -> str:
    """2 decimals, more when 2 would put the shown value on the wrong side of a flag bound."""
    lo, hi = cfg["page"]["flag_low"], cfg["page"]["flag_high"]
    ok = {"high": lambda x: x >= hi, "low": lambda x: x <= lo, "none": lambda x: lo < x < hi}.get(flag)
    for d in range(2, 11):
        s = f"{pct:.{d}f}"
        if ok is None or ok(float(s)):
            return s
    return repr(pct)


def evidence_summary(evidence: str | None, cfg: dict) -> str | None:
    """The index card's futures evidence summary (A123 decision 5), or None when the full text
    must be shown: the reading must be exactly "no evidence" and the items exactly "H1 not
    supported" to "H<n> not supported", in order, n = [futures] evidence_hypotheses. A
    supported, qualified, missing, repeated or extra item therefore always shows in full."""
    fc = cfg["futures"]
    n = fc.get("evidence_hypotheses")
    if not evidence or not n or ": " not in evidence:
        return None
    reading, items = evidence.split(": ", 1)
    if reading != "no evidence" or items.split("; ") != [f"H{i} not supported" for i in range(1, n + 1)]:
        return None
    return fc["evidence_summary"].format(n=n)


def fmt_change(change: float) -> str:
    """Signed, 2 decimals, more when 2 would show a false zero."""
    for d in range(2, 11):
        s = f"{change:+.{d}f}"
        if change == 0 or float(s) != 0:
            return s
    return repr(change)


def fmt_value(card, cfg: dict) -> str:
    """The card's value in its config value_format; a card with zero_text (inventory, A152) shows it for a
    value that rounds to zero. Futures and positioning have no zero_text, so their text is unchanged."""
    s = cfg[card.key]["value_format"].format(value=card.value)
    z = cfg[card.key].get("zero_text")
    if z is not None and s.lstrip("+-").replace(",", "").strip("0.") == "":
        return z
    return s


def fmt_card_change(card, cfg: dict) -> str:
    """The card's change: its config change_format when it has one (inventory, A152), else fmt_change
    (futures and positioning deliberately have no change_format, so their text is unchanged)."""
    fmt = cfg[card.key].get("change_format")
    return fmt.format(change=card.change) if fmt else fmt_change(card.change)


def note_for(card, cfg: dict) -> str | None:
    if not card.built:
        return None
    if card.status_text in (model.NOT_AVAILABLE, "data missing"):
        return card.problems[0]
    n, t = cfg["notes"], cfg["notes"][card.key]
    prefix = n["stale_prefix"].format(date=day(card.as_of_date)) if card.freshness == "stale" else ""
    shown = fmt_value(card, cfg)  # as on the card (A120)
    if "{abs}" in t["value"]:  # inventory (A152): the size, and above or below by the sign of the shown value
        if shown == cfg[card.key].get("zero_text"):
            value = t["value_equal"]
        else:
            value = t["value"].format(abs=shown.lstrip("+-"), side=t["side_below"] if shown.startswith("-")
                                      else t["side_above"])
    else:
        value = t["value"].format(value=shown)
    if card.flag in ("high", "low", "none"):
        rank = t["rank"].format(phrase=n[f"phrase_{card.flag}"], pct=fmt_pct(card.percentile, card.flag, cfg))
    elif card.flag == model.NO_PERCENTILE:
        rank = t["unranked"].format(phrase=n["no_percentile"])
    else:
        rank = t["unranked"].format(phrase=n["flag_not_available"])
    change = (t["change"].format(change=fmt_card_change(card, cfg)) if card.change is not None
              else n["no_change"])
    return f"{prefix}{value}{t['sep']}{rank}; {change}."


def own_text(page, cfg: dict | None = None) -> list:
    """(where, text, slots) for every piece of text the page writes itself. slots are the
    indicator-written values embedded in that text, the only parts the scan masks (P7, P8):
    a strip line's curve state readings, the parts of the futures evidence, and the file
    values a problem text records (model.Problem.values). The positioning evidence is skipped only when it equals an exact
    string in config [scan] exempt (P10); otherwise it is scanned whole."""
    cfg = cfg or model.load_config()
    exempt = set(cfg["scan"]["exempt"])
    # a [render] value may be a list of words (the Details-page count words, A140): each is scanned
    texts = [(f"render {k}", x, ()) for k, v in cfg.get("render", {}).items()
             for x in (v if isinstance(v, list) else [v])]
    footers = [cfg.get("footer", {}).get("sentences", [])] + list(cfg.get("footer", {}).get("pages", {}).values())
    texts += [("footer", s, ()) for f in footers for s in f if s not in exempt]
    for c in page.cards:
        texts += [(f"{c.key} name", c.name, ()), (f"{c.key} status", c.status_text, ())]
        texts += [(f"{c.key} problem", pr, model.problem_values(pr)) for pr in c.problems]
        if not c.built:
            continue
        texts += [(f"{c.key} label", c.headline_label, ()), (f"{c.key} unit", c.value_unit, ()),
                  (f"{c.key} window", c.window_label, ()), (f"{c.key} flag", c.flag, ()),
                  (f"{c.key} freshness", c.freshness, ()), (f"{c.key} change unit", c.change_unit, ()),
                  (f"{c.key} note", c.note, model.problem_values(c.note)),
                  (f"{c.key} scope", c.scope, ()), (f"{c.key} sample", c.sample, ())]
        for sline in c.secondary:
            texts += [(f"{c.key} secondary label", sline.label, ()),
                      (f"{c.key} secondary problem", sline.problem, model.problem_values(sline.problem))]
        if c.key == "futures":
            texts.append((f"{c.key} evidence", c.evidence, tuple(c.evidence.split(": ", 1)) if c.evidence else ()))
            texts.append((f"{c.key} evidence summary", evidence_summary(c.evidence, cfg), ()))
        elif c.evidence not in exempt:
            texts.append((f"{c.key} evidence", c.evidence, ()))
        if cfg[c.key].get("percentile_note"):  # its own test, after the evidence pair (V2 review)
            texts.append((f"{c.key} percentile note", cfg[c.key]["percentile_note"], ()))
    for h in page.header:
        texts += [("header", h.name, ()), ("header", h.freshness, ()), ("header", h.status_text, ())]
    texts += [("strip", ch.text, ch.slots) for ch in page.changes]
    k = page.contradictions
    texts += [("contradictions", t, ()) for t in k.flagged + k.not_flagged + k.flag_not_available + k.shared
              + k.not_compared + ((k.all_current,) if k.all_current else ())]
    return [(w, t, sl) for w, t, sl in texts if t]


def scan(page, cfg: dict) -> list:
    hits = []
    for where, text, slots in own_text(page, cfg):
        t = text
        for m in sorted(set(slots), key=len, reverse=True):
            t = t.replace(m, MASK)
        for found in DIRECTION.finditer(t):
            hits.append(f"{where}: {found.group(0)!r} in {text!r}")
    return hits


def scan_details(details: dict) -> list:
    """The word scan on the detail views' own text: titles, caveats, problems and the
    "no rows" text. Cell values, column names and reports are the indicators' text (P7)."""
    hits = []
    for key, sections in details.items():
        for s in sections:
            for what, text in (("title", s.title), ("caveat", s.caveat), ("problem", s.problem),
                               ("empty", s.empty), ("not built text", s.text if s.kind == "not_built" else None)):
                if not text:
                    continue
                t = text
                for m in sorted(set(model.problem_values(text)), key=len, reverse=True):
                    t = t.replace(m, MASK)
                for found in DIRECTION.finditer(t):
                    hits.append(f"{key} detail {what}: {found.group(0)!r} in {text!r}")
    return hits


def scan_summaries(summaries: dict) -> list:
    """The word scan on the Details pages' key tables and tenth lists (block h, A140): titles,
    headers, row labels, notes, intro, group lines, the "more" line and problems are the page's
    own text; the other cells (file values, the indicators' measure names) are not. A problem's
    recorded file values are masked, as elsewhere."""
    hits = []
    for key, s in summaries.items():
        k, t = s.key_table, s.tenth
        texts = [("key table title", k.title)] + [("key table header", h) for h in k.header]
        texts += [("key table row", r[0]) for r in k.rows] + [("key table note", n) for n in k.notes]
        texts += [("key table problem", p) for p in k.problems]
        texts += [("tenth title", t.title), ("tenth intro", t.intro), ("tenth more", t.more)]
        texts += [("tenth line", x.text) for x in t.lines] + [("tenth header", h) for x in t.lines for h in x.header]
        texts += [("tenth horizon", r[1]) for x in t.lines for r in x.rows]
        texts += [("tenth note", n) for n in t.notes] + [("tenth problem", p) for p in t.problems]
        if s.reading:  # the reading's sentences mask only their indicator-written values (tickers, labels)
            rd = s.reading
            texts += [("reading title", rd.title), ("howto title", rd.howto_title), ("source label", rd.source_label)]
            texts += [("reading sentence", model.Problem(x.text, x.values)) for x in rd.sentences]
            texts += [("reading problem", p) for p in rd.problems] + [("howto", h) for h in rd.howto]
        if s.chart:
            ch = s.chart
            texts += [("chart title", ch.title), ("chart caption", ch.caption), ("chart source", ch.source),
                      ("chart today", ch.today_label)] + [("chart problem", p) for p in ch.problems]
            texts += [("chart note", x) for x in ch.notes]
        for what, text in texts:
            if not text:
                continue
            m = text
            for v in sorted(set(model.problem_values(text)), key=len, reverse=True):
                m = m.replace(v, MASK)
            for found in DIRECTION.finditer(m):
                hits.append(f"{key} summary {what}: {found.group(0)!r} in {text!r}")
    return hits
