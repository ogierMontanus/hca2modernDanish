#!/usr/bin/env python3
"""
lang_guard.py - what may be modernized, and how (drama task, 1500-1730).

* **Work level**: only works whose `language` in the data repo's
  `data/works.tsv` is `da` are modernized (`work_info`). Latin (w12, w13,
  w22, w31) and German (w29, w30) works are refused.
* **Element level**: Danish plays carry Latin stage directions, role names,
  headings and songs. `classify` labels a text `da`, `la`, `de` or `mixed`
  from the share of function words of each language. Latin is not
  modernized but gets the LHS §14.3.1 treatment only (`latin_normalize`);
  mixed text is left as it is and listed for review.
* **Headings** (LHS §14.1, §9): `head_keywords` turns the Latin key words
  into Danish (`Actus`→`Akt`, `Scena`→`scene`, `Prologus`→`Prolog`) and
  Roman numerals into Arabic, but only where nothing else Latin is left in
  the heading.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # hca2modernDanish
SIBLINGS = ROOT.parent
DATA = SIBLINGS / "dansk-drama-1500-1700" / "data"
RENS = SIBLINGS / "dansk-drama-rens"

LATIN = set("""
# no Danish homographs here (et, est, de, ad, sit, vel, his, per, se are Danish too)
in cum dum sunt atque interea interim ipse ipsum ipsius ipso quod qui quae
quibus quam non ab ex sed ut vt iam hic nunc canitur cantabitur tacet inquiens
secum tacitus loquitur dicit dicat dicens apud prodit eius eijs eis suum suam
sese temporis illis ille illi illa illam etiam itidem postea deinde ibi rursus
luditur fidibus tympanis instrumentis musicis abit abeuntem accedit discedit egreditur
egrediuntur ingreditur ingrediuntur circumducunt circumducitur obuiat obviat petit
petunt procedunt venit sedentibus finitis auditis visis capto acceptis omnes omnis
gloria deo dei soli tibi tibj omni absoluo ecce bonum etc qvam quam quid qvidqvid ferendum
tempus adest primum regnum regnum quaerite qværite vna voce clamant dato responso
""".split())

GERMAN = set("""
und der die das ist nicht ich du wir ihr sie mit von zu auf aus bei nach wie was
wer wo ein eine einen dem den des mein dein sein unser euch mich dich sich auch noch
""".split())

DANISH = set("""
og och oc ieg jeg du hand han hun vi vj i at er det dit der som sig mig dig til thill
paa på saa så schall skal vill vil haffuer har icke ikke ey ej her men eller nu min
din med for om aff af fra eder vor daa da huad hvad thi den denne
""".split())

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "iiii": 4, "v": 5, "vi": 6, "vii": 7,
         "viii": 8, "ix": 9, "x": 10}

HEAD_KEYS = [  # LHS §14.1
    (r"\bAct(?:us)?[.:]?(?=\s|$)", "Akt"),
    (r"\bScen(?:a)?[.:]?(?=\s|$)", "scene"),
    (r"\bPrologus\b", "Prolog"),
    (r"\bEpilogus\b", "Epilog"),
    (r"\bComoedie\b", "komedie"),
    (r"\bTragoedie\b", "tragedie"),
]

WORD = re.compile(r"[^\W\d_]+")


def _norm_key(s: str) -> str:
    return s.split("_", 1)[0]


def work_info(key: str) -> dict:
    """Resolve 'w27' / a work_id / a TEI stem to work_id, language, TEI path."""
    works = list(csv.DictReader(open(DATA / "works.tsv", encoding="utf-8"), delimiter="\t"))
    row = None
    for w in works:
        if w["work_id"] == key or _norm_key(w["work_id"]) == key:
            row = w
            break
    stem = None
    if row is None:                      # maybe a stem
        stem = key
        row = next((w for w in works if w["work_id"] == _stem_to_work().get(key)), None)
    if row is None:
        raise SystemExit(f"unknown work: {key}")
    if stem is None:
        stem = _work_to_stem().get(row["work_id"])
    tei = RENS / "output" / "tei" / f"{stem}.xml" if stem else None
    return {"work_id": row["work_id"], "language": row["language"], "title": row["title"],
            "author": row["author_name"], "year": row["year_display"], "stem": stem,
            "tei": tei}


def _work_to_stem() -> dict:
    out = {}
    for r in csv.DictReader(open(DATA / "dsl_xml_map.tsv", encoding="utf-8"), delimiter="\t"):
        out.setdefault(r["work_id"], Path(r["xml_file"]).stem.replace("_", "-"))
    for r in csv.DictReader(open(DATA / "rens_map.tsv", encoding="utf-8"), delimiter="\t"):
        if r.get("rolle") == "primaer":
            out.setdefault(r["work_id"], r["stem"])
    return out


def _stem_to_work() -> dict:
    return {v: k for k, v in _work_to_stem().items()}


def classify(text: str) -> str:
    orig = WORD.findall(text)
    words = [w.lower() for w in orig]
    if not words:
        return "da"
    la = sum(w in LATIN for w in words) + sum(
        len(w) > 4 and not o[:1].isupper() and re.search(r"(us|um|orum|ibus|itur|untur|entes|antes|ae|æ)$", w)
        is not None and w not in DANISH for w, o in zip(words, orig)) * 0.5
    de = sum(w in GERMAN and w not in DANISH for w in words)
    da = sum(w in DANISH for w in words)
    n = len(words)
    if la / n >= 0.3 and da / n < 0.15:
        return "la"
    if de / n >= 0.3 and da / n < 0.15:
        return "de"
    if la / n >= 0.15 or (de / n >= 0.15 and da / n < 0.3):
        return "mixed"
    return "da"


def latin_normalize(text: str) -> str:
    """LHS §14.3.1: v initially before a vowel and between vowels, u after a
    consonant; diacritics dropped. Nothing else is changed."""
    def word(m):
        w = m.group(0)
        base = "".join(c for c in unicodedata.normalize("NFD", w)
                       if unicodedata.category(c) != "Mn")
        chars = list(base)
        vowels = "aeiouyAEIOUYæÆ"
        for i, c in enumerate(chars):
            if c not in "uvUV":
                continue
            prev = chars[i - 1] if i else ""
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            up = c.isupper()
            if (i == 0 and nxt and nxt in vowels) or (prev and prev in vowels and nxt and nxt in vowels):
                new = "v"
            else:
                new = "u"
            if prev.lower() == "q":
                new = "u"
            chars[i] = new.upper() if up else new
        return "".join(chars)
    return WORD.sub(word, text)


def roman_value(s: str) -> int | None:
    """Value of a well-formed Roman numeral up to 39 (iiii allowed), else None."""
    s = s.lower()
    if not re.fullmatch(r"x{0,3}(ix|iv|v?i{0,4})", s) or not s:
        return None
    val = {"i": 1, "v": 5, "x": 10}
    total = 0
    for i, c in enumerate(s):
        v = val[c]
        total += -v if i + 1 < len(s) and val[s[i + 1]] > v else v
    return total


def head_keywords(text: str) -> tuple[str, bool]:
    """(new heading, fully Danish?) per LHS §14.1 and §9."""
    out = text
    for pat, rep in HEAD_KEYS:
        out = re.sub(pat, rep, out)

    def roman(m):
        n = roman_value(m.group(1))
        return str(n) if n else m.group(1)
    out = re.sub(r"(?<=Akt )([IVXivx]+)\b", roman, out)
    out = re.sub(r"(?<=scene )([IVXivx]+)\b", roman, out)
    out = re.sub(r"\bAkt (\d+)\.?\s+scene", r"Akt \1, scene", out)
    rest = [w for w in WORD.findall(out) if w not in ("Akt", "scene", "Prolog", "Epilog",
                                                         "komedie", "tragedie")]
    return out, not rest


if __name__ == "__main__":
    import sys
    for a in sys.argv[1:]:
        print(work_info(a))
