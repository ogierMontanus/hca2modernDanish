#!/usr/bin/env python3
"""
run_drama.py - modernize a Danish play of 1500-1730 from the dansk-drama-rens TEI.

Task description: docs/TASK-drama-1500-1730.md (LHS guidelines as specification).

    python run_drama.py w27            # one work (key, work_id or TEI stem)
    python run_drama.py --all-da       # every Danish work with a TEI in dansk-drama-rens

Steps per work:
 1. lang_guard: refuse non-Danish works; classify every l/stage/head as da/la/mixed
 2. headings: LHS §14.1/§9 key words and numerals
 3. Latin elements: LHS §14.3.1 only, xml:lang="la"
 4. Danish words: lexicon -> grapheme rules -> DDO gate (period_engine)
 5. capitals: LHS §2.4
 6. rhyme guard: LHS §8.2 (a change that breaks a rhyme is withdrawn -> glossary)
 7. reports: verb plurals (LHS §5.1, tag_verb_plural), unresolved words, medium/low
    certainty, mixed-language elements, DDO coverage before/after

Output in output/drama/: <stem>_modern.xml (every changed word as
<choice><orig/><reg/></choice>), <stem>_changes.tsv, <stem>_review.md,
<stem>_glossary.tsv.
"""
from __future__ import annotations

import argparse
import collections
import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools" / "normalisering" / "tools"
sys.path.insert(0, str(TOOLS))

import lang_guard as lg                     # noqa: E402
from period_engine import Modernizer, SUSPECT  # noqa: E402

OUT = ROOT / "output" / "drama"

TEI = "http://www.tei-c.org/ns/1.0"
T = "{%s}" % TEI
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

# elements whose text is never touched
SKIP = {"note", "fw", "orig", "reg", "choice", "speaker", "foreign", "sic", "corr", "abbr",
        "expan", "pb", "lb", "milestone", "gap"}
TOKEN = re.compile(r"(?:[^\W\d_]|\[[^\]\s]*\])+")

# names that keep their capital (LHS §2.4, §12); speaker forms are added per work
NAMES = {"gud", "guds", "jesus", "jesu", "christus", "christi", "christe", "krist", "maria",
         "mundus", "mundi", "pauper", "morio", "claus", "schøt", "schøtt", "satan",
         "lucifer", "abraham", "david", "salomon", "rom", "danmark"}


@dataclass
class Tok:
    orig: str
    modern: str
    status: str = "same"
    cert: str = ""
    rules: list = field(default_factory=list)
    lhs: str = ""
    proposal: str = ""
    withdrawn: bool = False

    @property
    def changed(self) -> bool:
        return self.modern != self.orig and not self.withdrawn


@dataclass
class Line:
    el: etree._Element
    kind: str                    # l | stage | head
    lang: str
    n: str
    toks: list = field(default_factory=list)
    slots: list = field(default_factory=list)   # (owner, attr, pieces)

    def text(self, modern: bool) -> str:
        out = []
        for _, _, pieces in self.slots:
            for p in pieces:
                if isinstance(p, Tok):
                    out.append(p.modern if (modern and p.changed) else p.orig)
                else:
                    out.append(p)
        return " ".join("".join(out).split())


# ---------------------------------------------------------------- tokenizing

def tokenize(text: str, m: Modernizer) -> list:
    pieces, pos = [], 0
    for mt in TOKEN.finditer(text or ""):
        if mt.start() > pos:
            pieces.append(text[pos:mt.start()])
        w = mt.group(0)
        bare = w.replace("[", "").replace("]", "")
        r = m.token(bare)
        modern = r.modern if r.changed else w
        pieces.append(Tok(w, modern, r.status, r.cert, r.rules, r.lhs, r.proposal))
        pos = mt.end()
    if pos < len(text or ""):
        pieces.append(text[pos:])
    return pieces


def collect_slots(el, m: Modernizer) -> list:
    """(owner, 'text'|'tail', pieces) for every text slot inside el, skipping SKIP."""
    slots = []

    def walk(e):
        if e.text:
            slots.append((e, "text", tokenize(e.text, m)))
        for c in e:
            if isinstance(c.tag, str) and etree.QName(c).localname not in SKIP:
                walk(c)
            if c.tail:
                slots.append((c, "tail", tokenize(c.tail, m)))
    walk(el)
    return slots


# ---------------------------------------------------------------- capitals (§2.4)

def apply_case(lines: list[Line], protect: set[str]) -> None:
    sentence_start = True
    prev_sp = None
    for ln in lines:
        if ln.lang != "da" or ln.kind == "head":
            sentence_start = True
            continue
        sp = ln.el.getparent()
        if ln.kind == "l" and sp is not prev_sp:
            sentence_start = True
            prev_sp = sp
        first = True
        for _, _, pieces in ln.slots:
            for p in pieces:
                if not isinstance(p, Tok):
                    if re.search(r"[.!?]\s*$", p.strip()) and p.strip():
                        sentence_start = True
                    continue
                low = p.modern.lower()
                base = p.modern
                if low.strip("[]") in protect or p.modern in ("Gud", "Guds", "Jesu", "Jesus", "Krist"):
                    new = base[:1].upper() + base[1:]
                elif p.orig == "I" and not first:
                    new = base            # pronoun I or preposition i: review
                elif sentence_start or (first and ln.kind == "stage"):
                    new = base[:1].upper() + base[1:]
                else:
                    new = base[:1].lower() + base[1:]
                if new != p.modern:
                    if p.modern == p.orig:
                        p.status, p.lhs, p.cert = "case", "2.4", "high"
                        p.rules = ["CASE"]
                    else:
                        p.rules = p.rules + ["CASE"]
                    p.modern = new
                sentence_start = False
                first = False
        txt = ln.text(modern=False)
        sentence_start = bool(re.search(r"[.!?]$", txt))


# ---------------------------------------------------------------- rhyme guard (§8.2)

VOW = "aeiouyæøå"
RHYME_WINDOW = 4


def sound_key(word: str) -> str:
    """Rhyme key on a rough sound form, the same function for old and modern
    spelling: aa/å, ff(u)/v, th/t, ck/ch/k, silent d (nd, ld, dt), double
    consonants, e/æ and i/j are levelled; the key runs from the stressed
    vowel (the last one, or the one before a final unstressed e) to the end."""
    w = re.sub(r"[^\wæøå]", "", word.lower())
    for a, b in (("aa", "å"), ("sch", "sk"), ("ck", "k"), ("ch", "k"), ("th", "t"),
                 ("dtz", "s"), ("tz", "s"), ("dt", "t"), ("æ", "e"), ("ö", "ø"), ("w", "v")):
        w = w.replace(a, b)
    w = re.sub(r"ff[uv](?=[%s])" % VOW, "v", w)
    w = re.sub(r"(?<=[%s])u(?=[%s])" % (VOW, VOW), "v", w)
    w = re.sub(r"(?<=[^%s])i(?=[%s])" % (VOW, VOW), "j", w)
    w = re.sub(r"^u(?=[%s])" % VOW, "v", w)
    w = re.sub(r"^v(?=[^%s])" % VOW, "u", w)
    w = w.replace("gt", "kt")
    w = w.replace("dst", "st")
    w = re.sub(r"(?<=[nl])d$", "", w)
    if len(re.findall(r"[%s]+" % VOW, w)) >= 2:
        w = re.sub(r"i([strn]|ns|ne|de|nd)$", r"e\1", w)
    w = re.sub(r"(.)\1", r"\1", w)
    groups = [m.start() for m in re.finditer(r"[%s]+" % VOW, w)]
    if not groups:
        return w
    if len(groups) >= 2 and re.search(r"e[rnst]?$", w) and groups[-1] >= len(w) - 2:
        return w[groups[-2]:]
    return w[groups[-1]:]


def rhyme_guard(lines: list[Line], glossary: list) -> int:
    """Pairs lines whose last words rhymed in the original (same sound key
    within RHYME_WINDOW lines); if modernizing changed a last word's key so
    that the pair no longer matches, that change is withdrawn (LHS §8.2) and
    the form goes to the glossary."""
    withdrawn = 0
    by_div = collections.defaultdict(list)
    for ln in lines:
        if ln.kind == "l" and ln.lang == "da" and ln.toks:
            div = next(ln.el.iterancestors(T + "div"), None)
            by_div[id(div)].append(ln)
    for group in by_div.values():
        keys = [sound_key(ln.toks[-1].orig) for ln in group]
        partner: dict[int, int] = {}
        for i in range(len(group)):
            if i in partner:
                continue
            for j in range(i + 1, min(len(group), i + RHYME_WINDOW + 1)):
                if j not in partner and keys[i] and keys[i] == keys[j]:
                    partner[i], partner[j] = j, i
                    break
        for i, j in partner.items():
            if j < i:
                continue
            a, b = group[i], group[j]
            ma = sound_key(a.toks[-1].modern if a.toks[-1].changed else a.toks[-1].orig)
            mb = sound_key(b.toks[-1].modern if b.toks[-1].changed else b.toks[-1].orig)
            if ma == mb:
                continue
            for ln in (a, b):
                last = ln.toks[-1]
                if last.changed and sound_key(last.modern) != sound_key(last.orig):
                    old = last.modern
                    last.withdrawn = True
                    withdrawn += 1
                    glossary.append((ln.n, last.orig, old, "rhyme kept (LHS §8.2)",
                                     f"{a.text(False)} / {b.text(False)}"))
    return withdrawn


# ---------------------------------------------------------------- writing

def write_back(ln: Line) -> None:
    for owner, attr, pieces in ln.slots:
        if not any(isinstance(p, Tok) and p.changed for p in pieces):
            continue
        buf, nodes = "", []
        for p in pieces:
            if isinstance(p, Tok) and p.changed:
                ch = etree.Element(T + "choice")
                o = etree.SubElement(ch, T + "orig")
                o.text = p.orig
                rg = etree.SubElement(ch, T + "reg")
                rg.text = p.modern
                rg.set("type", "lhs" + (p.lhs.split(",")[0] if p.lhs else "2").replace(".", "_"))
                rg.set("subtype", "+".join(p.rules) or p.status)
                if p.cert and p.cert != "high":
                    rg.set("cert", p.cert)
                nodes.append((buf, ch))
                buf = ""
            else:
                buf += p.orig if isinstance(p, Tok) else p
        if attr == "text":
            owner.text = nodes[0][0] if nodes else buf
            for i, (_, ch) in enumerate(nodes):
                ch.tail = nodes[i + 1][0] if i + 1 < len(nodes) else buf
                owner.insert(i, ch)
        else:
            parent = owner.getparent()
            idx = parent.index(owner)
            owner.tail = nodes[0][0]
            for i, (_, ch) in enumerate(nodes):
                ch.tail = nodes[i + 1][0] if i + 1 < len(nodes) else buf
                parent.insert(idx + 1 + i, ch)


def header_note(tree, info) -> None:
    hdr = tree.find(f".//{T}teiHeader")
    enc = hdr.find(T + "encodingDesc")
    if enc is None:
        enc = etree.SubElement(hdr, T + "encodingDesc")
    ed = enc.find(T + "editorialDecl")
    if ed is None:
        ed = etree.SubElement(enc, T + "editorialDecl")
    norm = etree.SubElement(ed, T + "normalization")
    p = etree.SubElement(norm, T + "p")
    p.text = ("Moderniseret retskrivning efter LHS' Retningslinjer for ortografisk modernisering "
              "(DSL 2016) med hca2modernDanish/run_drama.py. Hvert ændret ord står som "
              "choice/orig+reg; reg/@type = LHS-afsnit, reg/@subtype = regel-id "
              "(tools/normalisering/rules/rules_1500-1730.tsv, lexicon_1500-1730.tsv), "
              "reg/@cert = sikkerhed når den ikke er høj. Latinske elementer har xml:lang='la' "
              "og er kun behandlet efter LHS §14.3.1. Se docs/TASK-drama-1500-1730.md.")


# ---------------------------------------------------------------- main per work

def run(key: str, m: Modernizer) -> dict:
    info = lg.work_info(key)
    if info["language"] != "da":
        print(f"{key}: language {info['language']!r} - not modernized (Danish works only)")
        return {"refused": True}
    if not info["tei"] or not info["tei"].exists():
        print(f"{key}: no TEI in dansk-drama-rens/output/tei ({info['stem']})")
        return {"refused": True}
    stem = info["stem"]
    tree = etree.parse(str(info["tei"]))
    body = tree.find(f".//{T}body")

    protect = set(NAMES)
    for sp in body.iter(T + "speaker"):            # role names, not Danish words
        for w in lg.WORD.findall("".join(sp.itertext())):
            if (w[:1].isupper() and len(w) >= 4 and w.lower() not in m.ddo
                    and m.token(w).status in ("unresolved", "same")):
                protect.add(w.lower())
    for ci in tree.iter(T + "castItem", T + "role", T + "persName"):
        for w in lg.WORD.findall("".join(ci.itertext())):
            protect.add(w.lower())
    m_local = m                                       # names are never modernized
    m_local._cache.clear()
    protect_lex = {w: {"modern": w, "lhs": "12", "src": "name", "cert": "high"}
                   for w in protect if w not in m_local.lex}
    saved = dict(m_local.lex)
    m_local.lex.update(protect_lex)

    lines: list[Line] = []
    review = collections.defaultdict(list)
    for el in body.iter(T + "l", T + "stage", T + "head"):
        if any(a.tag in (T + "l", T + "stage", T + "head") for a in el.iterancestors()):
            continue
        kind = etree.QName(el).localname
        text = " ".join("".join(t for t in el.itertext()).split())
        if kind == "head":
            reg = el.find(T + "reg")
            target = reg if reg is not None else el
            src = " ".join("".join(target.itertext()).split())
            new, clean = lg.head_keywords(src)
            if clean and new != src and len(target) == 0:
                target.text = new
                review["headings"].append(f"{src} → {new}")
            elif new != src:
                review["headings (R: Latin left)"].append(f"{src} → {new}?")
            lines.append(Line(el, kind, "head", ""))
            continue
        lang = lg.classify(text)
        if kind == "stage" and lang != "da" and "," in text:
            caps = [w for w in lg.WORD.findall(text) if w[:1].isupper()]
            if len(caps) >= 0.6 * len(lg.WORD.findall(text)):
                lang = "la"                           # list of (Latin) role names
        ln = Line(el, kind, lang, el.get("n") or "")
        if lang == "la":
            el.set(XML_LANG, "la")
            for e in [el] + [d for d in el.iterdescendants() if isinstance(d.tag, str)
                             and etree.QName(d).localname not in SKIP]:
                if e.text:
                    e.text = lg.latin_normalize(e.text)
                if e is not el and e.tail:
                    e.tail = lg.latin_normalize(e.tail)
        elif lang in ("mixed", "de"):
            review[f"{lang} elements (left as they are)"].append(f"{kind} {ln.n}: {text}")
        else:
            ln.slots = collect_slots(el, m_local)
            ln.toks = [p for _, _, ps in ln.slots for p in ps if isinstance(p, Tok)]
        lines.append(ln)

    apply_case(lines, protect)
    glossary: list = []
    withdrawn = rhyme_guard(lines, glossary)

    # statistics and change list before writing
    da_toks = [t for ln in lines for t in ln.toks]
    def known(w):
        w = w.lower().strip("[]").replace("[", "").replace("]", "").rstrip("'")
        return w in m.ddo and w not in SUSPECT
    before = sum(known(t.orig) for t in da_toks)
    after = sum(known(t.modern if t.changed else t.orig) or t.orig.lower() in protect
                for t in da_toks)
    changes = []
    for ln in lines:
        for t in ln.toks:
            if t.changed:
                changes.append((ln.kind, ln.n, t.orig, t.modern, "+".join(t.rules), t.lhs,
                                t.cert, t.status))
            elif t.status == "unresolved":
                review["unresolved"].append(t.orig)
            if t.changed and t.cert in ("medium", "low"):
                review[f"cert {t.cert}"].append(f"{t.orig} → {t.modern}")
            if t.orig == "I" and t.status != "lex":
                review["I: pronoun or preposition (LHS §2.4)"].append(f"l {ln.n}: {ln.text(False)}")
            if t.orig.lower() == "dit":
                review["dit: det or possessive dit"].append(f"l {ln.n}: {ln.text(False)}")

    # verb plurals (LHS §5.1): report only
    plural = []
    try:
        import tag_verb_plural as tvp
        sents = []
        for sp in body.iter(T + "sp"):
            txt = " ".join(ln.text(True) for ln in lines if ln.el.getparent() is sp and ln.toks)
            if txt:
                sents.append(txt)
        ddo = {w for w in m.ddo}
        plural = tvp.window_candidates(sents, ddo)
    except Exception as e:                       # pragma: no cover
        review["verb-plural tagger"].append(f"not run: {e}")

    for ln in lines:
        if ln.toks:
            write_back(ln)
    header_note(tree, info)
    m_local.lex.clear()
    m_local.lex.update(saved)
    m_local._cache.clear()

    OUT.mkdir(parents=True, exist_ok=True)
    tree.write(str(OUT / f"{stem}_modern.xml"), encoding="UTF-8", xml_declaration=True)
    with open(OUT / f"{stem}_changes.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["element", "n", "orig", "modern", "rules", "lhs", "cert", "status"])
        w.writerows(changes)
    with open(OUT / f"{stem}_glossary.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["n", "orig", "would_be", "reason", "rhyme_pair"])
        w.writerows(glossary)

    stats = {
        "work": info["work_id"], "lines": sum(1 for ln in lines if ln.kind == "l"),
        "latin": sum(1 for ln in lines if ln.lang == "la"),
        "mixed": sum(1 for ln in lines if ln.lang in ("mixed", "de")),
        "tokens": len(da_toks), "changed": len(changes),
        "ddo_before": before / max(1, len(da_toks)), "ddo_after": after / max(1, len(da_toks)),
        "withdrawn": withdrawn, "plural": len(plural),
        "unresolved": len(review["unresolved"]),
    }
    write_review(OUT / f"{stem}_review.md", info, stats, review, plural, changes)
    print(f"{key}: {stats['lines']} l, {stats['tokens']} Danish tokens, {stats['changed']} changed; "
          f"DDO {stats['ddo_before']:.1%} -> {stats['ddo_after']:.1%}; "
          f"{stats['latin']} Latin / {stats['mixed']} mixed elements; "
          f"{withdrawn} rhyme withdrawals; {len(plural)} verb-plural candidates; "
          f"{stats['unresolved']} unresolved tokens")
    print(f"  -> {OUT / (stem + '_modern.xml')}")
    return stats


def write_review(path, info, stats, review, plural, changes) -> None:
    by_lhs = collections.Counter((c[5] or "-").split(",")[0] for c in changes)
    L = [f"# Review: {info['title']} ({info['work_id']})", "",
         "Generated by `run_drama.py`. Nothing below is applied (LHS treatment **R**); "
         "decisions go into `tools/normalisering/rules/lexicon_1500-1730.tsv`.", "",
         "## Figures", "",
         f"- verse lines: {stats['lines']}; Danish tokens: {stats['tokens']}; changed: {stats['changed']}",
         f"- DDO coverage of Danish tokens: {stats['ddo_before']:.1%} before, {stats['ddo_after']:.1%} after",
         f"- Latin elements (LHS §14.3.1 only): {stats['latin']}; mixed/German left as is: {stats['mixed']}",
         f"- changes withdrawn to keep a rhyme (LHS §8.2): {stats['withdrawn']} (see `_glossary.tsv`)",
         "", "Changes per LHS section: " + ", ".join(f"§{k} {v}" for k, v in sorted(by_lhs.items())),
         ""]
    if plural:
        L += ["## Verb plurals (LHS §5.1) - candidates from tag_verb_plural.py", ""]
        for c in plural[:300]:
            L.append(f"- `{c.token}` → `{c.modern_form}` ({c.method}, {c.confidence:.2f}): {c.sentence[:120]}")
        L.append("")
    order = ["headings", "headings (R: Latin left)", "unresolved", "cert low", "cert medium",
             "dit: det or possessive dit", "I: pronoun or preposition (LHS §2.4)"]
    for k in order + sorted(set(review) - set(order)):
        if k not in review:
            continue
        items = review[k]
        L += [f"## {k} ({len(items)})", ""]
        if k in ("unresolved", "cert low", "cert medium"):
            cnt = collections.Counter(items)
            for it, n in cnt.most_common():
                L.append(f"- {n}× `{it}`")
        else:
            for it in items:
                L.append(f"- {it}")
        L.append("")
    path.write_text("\n".join(L), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("works", nargs="*", help="w27, a work_id or a TEI stem")
    ap.add_argument("--all-da", action="store_true", help="every Danish work with a TEI")
    a = ap.parse_args()
    keys = list(a.works)
    if a.all_da:
        for r in csv.DictReader(open(lg.DATA / "works.tsv", encoding="utf-8"), delimiter="\t"):
            if r["language"] == "da":
                keys.append(r["work_id"])
    if not keys:
        ap.error("name a work or use --all-da")
    m = Modernizer()
    for k in keys:
        run(k, m)


if __name__ == "__main__":
    main()
