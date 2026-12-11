#!/usr/bin/env python3
"""Checks for the 1500-1730 drama modernization (run_drama.py).

    python tools/normalisering/tests/test_drama.py [w27]

Needs the sibling checkouts dansk-drama-rens and dansk-drama-1500-1700.
Exit 0 when every check passes.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "normalisering" / "tools"))
import lang_guard as lg                       # noqa: E402
from period_engine import Modernizer, load_rules, expand  # noqa: E402

T = "{http://www.tei-c.org/ns/1.0}"
XL = "{http://www.w3.org/XML/1998/namespace}lang"
fail = 0


def check(name, cond, detail=""):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  ({detail})" if detail and not cond else ""))
    fail |= not cond


def text(el, side):
    """Text of el with <choice> read as orig or reg; notes left out."""
    out = []

    def walk(e):
        if e.text:
            out.append(e.text)
        for c in e:
            n = etree.QName(c).localname if isinstance(c.tag, str) else ""
            if n == "choice":
                out.append(c.find(T + side).text or "")
            elif n != "note" and isinstance(c.tag, str):
                walk(c)
            if c.tail:
                out.append(c.tail)
    walk(el)
    return " ".join("".join(out).split())


def main(key="w27"):
    info = lg.work_info(key)
    print(f"== run_drama.py {key} ==")
    r = subprocess.run([sys.executable, str(ROOT / "run_drama.py"), key], capture_output=True, text=True)
    check("runs", r.returncode == 0, r.stderr[-300:])
    out = ROOT / "output" / "drama" / f"{info['stem']}_modern.xml"
    src = etree.parse(str(info["tei"]))
    mod = etree.parse(str(out))
    sl, ml = list(src.iter(T + "l")), list(mod.iter(T + "l"))
    check("same number of <l>", len(sl) == len(ml), f"{len(sl)} vs {len(ml)}")

    bad = [(a.get("n"), text(a, "orig"), text(b, "orig")) for a, b in zip(sl, ml)
           if b.get(XL) != "la" and text(a, "orig") != text(b, "orig")]
    check("round trip: orig side of every Danish <l> = source", not bad, str(bad[:3]))

    latin = [(a, b) for a, b in zip(list(src.iter(T + "stage", T + "l")),
                                    list(mod.iter(T + "stage", T + "l"))) if b.get(XL) == "la"]
    bad = [text(b, "orig") for a, b in latin if text(b, "orig") != lg.latin_normalize(text(a, "orig"))]
    check(f"{len(latin)} Latin elements changed by LHS §14.3.1 only", not bad, str(bad[:2]))
    check("no <choice> inside a Latin element",
          not any(b.find(f".//{T}choice") is not None for _, b in latin))

    heads = [" ".join("".join(h.find(T + "reg").itertext()).split())
             for h in mod.iter(T + "head") if h.find(T + "reg") is not None]
    if key.startswith("w27"):
        check("Actus I Scena 1. -> Akt 1, scene 1.", "Akt 1, scene 1." in heads, str(heads[:3]))
        pairs = {(c.find(T + "orig").text, c.find(T + "reg").text) for c in mod.iter(T + "choice")}
        check("hanom -> ham (LHS §10)", ("hanom", "ham") in pairs)
        check("vdj -> i (LHS §2.1)", ("vdj", "i") in pairs)
        check("haffuer -> har (LHS §5.1)", ("haffuer", "har") in pairs)

    print("== Latin work refused ==")
    r = subprocess.run([sys.executable, str(ROOT / "run_drama.py"), "w12"], capture_output=True, text=True)
    check("w12 (la) not modernized", "not modernized" in r.stdout, r.stdout)

    print("== engine ==")
    m = Modernizer()
    # case-only changes (names, LHS §2.4) and ODS-only matches (cert low, in the
    # review) are left out: the engine alone does not know the names
    regs = {c.find(T + "reg").text for c in mod.iter(T + "choice")
            if c.find(T + "reg").text.lower() != (c.find(T + "orig").text or "").lower()
            and c.find(T + "reg").get("cert") != "low"}
    moved = [w for w in regs if w and m.token(w).modern.lower() != w.lower()
             and m.token(w).status != "lex"]
    check("idempotent: modern forms are not changed again", not moved, str(sorted(moved)[:10]))
    big = max(len(expand(w, load_rules())) for w in ("hellffuedis", "thienniste", "schiønneste"))
    check("candidate set stays bounded", big <= 256, str(big))

    print("ALL TESTS PASSED" if not fail else "SOME TESTS FAILED")
    return fail


if __name__ == "__main__":
    sys.exit(main(*(sys.argv[1:] or ["w27"])))
