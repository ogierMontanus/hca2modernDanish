#!/usr/bin/env python3
"""
period_engine.py - token modernizer for Danish 1500-1730 (drama task).

Unlike rule_engine.py (literal substitution to a fixpoint, tuned to the HCA
period), this engine works on one word at a time:

1. **Lexicon** (`lexicon_1500-1730.tsv`, enabled rows only) wins outright.
2. If the old form is already a modern word (DDO) and not on the
   `SUSPECT` list of old forms that DDO happens to contain (abbreviations,
   foreign words: `oss`, `vj`, `dj`), it is kept.
3. Otherwise the **grapheme rules** (`rules_1500-1730.tsv`) are applied in
   order, each *once* (no fixpoint, so a rule cannot re-trigger itself and
   the table cannot loop). A rule's target may list alternatives with `|`;
   each alternative branches the candidate set, in preference order.
4. The first candidate that DDO knows is the modern form (cert `high` if it
   took one branch, `medium` if alternatives had to be tried). A candidate
   only the ODS lemma list knows is taken with cert `low`. If nothing is
   known, the word is **left as it is** and reported as unresolved.

Every result carries the ids of the rules that produced it, so each change
in the output can be traced to a rule and from there to LHS / Ret og Skrift /
Dansk Sproghistorie (columns `lhs`, `rp`, `cite`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_HERE = Path(__file__).resolve().parent
NORM = _HERE.parent
ROOT = NORM.parent.parent
RULES = NORM / "rules" / "rules_1500-1730.tsv"
LEXICON = NORM / "rules" / "lexicon_1500-1730.tsv"
CANDIDATES = NORM / "rules" / "lexicon_1500-1730_candidates.tsv"
DDO = ROOT / "resources" / "dictionaries" / "ddo" / "ddo_DDO.dic"
ODS = ROOT / "resources" / "dictionaries" / "ods-lemma" / "ods_lemmas_extracted.tsv"

MAX_CANDIDATES = 256

# Old forms that DDO lists for another reason (abbreviation, foreign word,
# rare homograph). They never short-circuit step 2; the lexicon decides.
SUSPECT = {
    # abbreviations / foreign words / letters in DDO
    "oss", "vj", "dj", "di", "udi", "j", "est", "aff", "all", "vill", "giff",
    # old forms that are a different modern word (homographs)
    "hinder", "dit", "hand", "ner", "huer", "kunde", "skulde", "vilde",
    "gierne", "eder", "eders", "kere", "thi", "ey", "huo", "met", "led",
}


@dataclass
class Rule:
    id: str
    pattern: re.Pattern
    targets: list[str]
    lhs: str = ""
    rp: str = ""
    cite: str = ""


@dataclass
class Result:
    orig: str
    modern: str
    status: str                 # lex | kept | rule | ods | unresolved | same
    cert: str = ""
    rules: list[str] = field(default_factory=list)
    lhs: str = ""
    proposal: str = ""          # best guess when unresolved

    @property
    def changed(self) -> bool:
        return self.modern != self.orig


def _rows(path: Path):
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        yield line.split("\t")


def load_rules(path: Path = RULES) -> list[Rule]:
    """id  pattern  target(s)  lhs  rp  cite  enabled"""
    out = []
    for c in _rows(path):
        c += [""] * (7 - len(c))
        if c[6].strip() not in ("1", ""):
            continue
        out.append(Rule(c[0], re.compile(c[1]), c[2].split("|"), c[3], c[4], c[5]))
    return out


def load_lexicon(*paths: Path) -> dict[str, dict]:
    """orig  modern  lhs  source  cert  enabled  note  -- first file wins."""
    lex: dict[str, dict] = {}
    for p in paths:
        if not Path(p).exists():
            continue
        for c in _rows(p):
            c += [""] * (7 - len(c))
            if c[5].strip() != "1":
                continue
            key = c[0].lower()
            if key not in lex:
                lex[key] = {"modern": c[1], "lhs": c[2], "src": c[3], "cert": c[4] or "high"}
    return lex


def load_ddo(path: Path = DDO) -> set[str]:
    with open(path, encoding="utf-8-sig") as f:
        return {l.strip().lower() for l in f if l.strip()}


def load_ods(path: Path = ODS) -> set[str]:
    words = set()
    if Path(path).exists():
        for c in _rows(path):
            if c and c[0] != "word":
                words.add(c[0].lower())
    return words


def expand(word: str, rules: list[Rule]) -> list[tuple[str, tuple[str, ...], int]]:
    """All candidates in preference order: (form, rule ids, n non-first branches)."""
    cands = [(word, (), 0)]
    for r in rules:
        nxt, seen = [], set()
        for form, ids, alt in cands:
            if not r.pattern.search(form):
                if form not in seen:
                    seen.add(form)
                    nxt.append((form, ids, alt))
                continue
            for k, t in enumerate(r.targets):
                f2 = r.pattern.sub(t, form)
                if f2 not in seen:
                    seen.add(f2)
                    nxt.append((f2, ids + ((r.id,) if f2 != form else ()), alt + (k > 0)))
        cands = nxt[:MAX_CANDIDATES]
    return cands


def recase(model: str, form: str) -> str:
    if model[:1].isupper():
        return form[:1].upper() + form[1:]
    return form


class Modernizer:
    def __init__(self, rules=None, lexicon=None, ddo=None, ods=None):
        self.rules = rules if rules is not None else load_rules()
        self.lex = lexicon if lexicon is not None else load_lexicon(LEXICON, CANDIDATES)
        self.ddo = ddo if ddo is not None else load_ddo()
        self.ods = ods if ods is not None else load_ods()
        self._cache: dict[str, Result] = {}

    def token(self, tok: str) -> Result:
        low = tok.lower()
        if low not in self._cache:
            self._cache[low] = self._resolve(low)
        r = self._cache[low]
        return Result(tok, recase(tok, r.modern), r.status, r.cert, list(r.rules), r.lhs,
                      r.proposal)

    def _resolve(self, low: str) -> Result:
        if low in self.lex:
            e = self.lex[low]
            return Result(low, e["modern"], "lex", e["cert"], [f"LEX:{low}"], e["lhs"])
        if low in self.ddo and low not in SUSPECT:
            return Result(low, low, "same", "high")
        cands = expand(low, self.rules)
        for form, ids, alt in cands:
            if form in self.ddo and (form != low or low not in SUSPECT):
                return Result(low, form, "rule" if ids else "same",
                              "high" if alt == 0 else "medium", list(ids),
                              self._lhs(ids))
        for form, ids, alt in cands:
            if ids and form in self.ods:
                return Result(low, form, "ods", "low", list(ids), self._lhs(ids))
        if low in self.ddo:              # a SUSPECT form no rule could improve
            return Result(low, low, "same", "low")
        best = cands[-1][0] if cands else low
        return Result(low, low, "unresolved", "", [],
                      proposal=best if best != low else "")

    def _lhs(self, ids) -> str:
        by = {r.id: r.lhs for r in self.rules}
        return ",".join(sorted({by[i] for i in ids if by.get(i)}))


if __name__ == "__main__":
    import sys
    m = Modernizer()
    for w in sys.argv[1:]:
        r = m.token(w)
        print(f"{w}\t{r.modern}\t{r.status}\t{r.cert}\t{','.join(r.rules)}\t{r.proposal}")
